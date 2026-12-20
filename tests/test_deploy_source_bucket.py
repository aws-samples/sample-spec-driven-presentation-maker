# SPDX-License-Identifier: MIT-0
"""`scripts/deploy.sh` — the S3 bucket that carries the CodeBuild source.

The rules under test: the bucket name is in the S3 account regional namespace (``-an``);
every call against it except ``create-bucket`` passes ``--expected-bucket-owner``; a bucket
that is not owned by the account, or cannot be created in that namespace, stops the script
before anything is packaged or uploaded; a bucket the script creates gets Block Public
Access and a 7-day expiry, an existing bucket is left as it is.

The real script runs in an empty directory with a fake ``aws`` (answers from env vars,
logs every argv), a fake ``zip`` and a no-op ``sleep`` first on ``PATH``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy.sh"
ACCOUNT = "111122223333"
POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="the fake aws is a script with a shebang")
pytestmark = POSIX_ONLY

HEAD_404 = "An error occurred (404) when calling the HeadBucket operation: Not Found"
HEAD_403 = "An error occurred (403) when calling the HeadBucket operation: Forbidden"
ORG_ERRORS = {
    "missing": "An error occurred (ValidationError) when calling the DescribeStacks operation: "
    "Stack with id SdpmOrg does not exist",
    "denied": "An error occurred (AccessDenied) when calling the DescribeStacks operation: not authorized",
}

FAKE_AWS = """#!{python}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_AWS_LOG"], "a") as handle:
    handle.write(json.dumps(args) + "\\n")

def query():
    return args[args.index("--query") + 1] if "--query" in args else ""

cmd = args[:2]
if args[:1] == ["--version"]:
    print("aws-cli/2.0.0 Python/3.8.0 Linux/5.10 exe/x86_64")
elif cmd == ["sts", "get-caller-identity"]:
    print("{account}")
elif cmd == ["s3api", "head-bucket"]:
    head = os.environ["FAKE_AWS_HEAD"]
    if head == "200":
        print("{{}}")
    else:
        sys.stderr.write({head_errors}[head] + "\\n")
        sys.exit(254)
elif cmd == ["s3api", "create-bucket"]:
    create = os.environ["FAKE_AWS_CREATE"]
    if create == "unknown-option":
        sys.stderr.write("aws: [ERROR]: An error occurred (ParamValidation): Unknown options: --bucket-namespace, account-regional\\n")
        sys.exit(252)
    if create == "fail":
        sys.stderr.write("An error occurred (InvalidRequest) when calling the CreateBucket operation: not supported\\n")
        sys.exit(254)
    print("{{}}")
elif cmd in (["s3api", "put-public-access-block"], ["s3api", "put-bucket-lifecycle-configuration"],
             ["s3api", "put-object"], ["s3api", "head-object"], ["iam", "get-role"],
             ["codebuild", "update-project"]):
    pass
elif cmd == ["codebuild", "batch-get-projects"]:
    print("sdpm-deploy")
elif cmd == ["codebuild", "start-build"]:
    print("build-1")
elif cmd == ["codebuild", "batch-get-builds"]:
    print({{"builds[0].buildStatus": "SUCCEEDED", "builds[0].currentPhase": "COMPLETED"}}.get(query(), "None"))
elif cmd == ["cloudformation", "describe-stacks"] and "SdpmOrg" in args:
    org = os.environ["FAKE_AWS_ORG"]
    if org == "exists":
        print("SdpmOrg")
    else:
        sys.stderr.write({org_errors}[org] + "\\n")
        sys.exit(254)
elif cmd == ["cloudformation", "describe-stacks"]:
    pass
elif cmd == ["cloudformation", "delete-stack"]:
    pass
elif cmd == ["cloudformation", "wait"]:
    sys.exit(255 if os.environ["FAKE_AWS_ORG_DELETE"] == "fail" else 0)
else:
    sys.exit(99)
"""

FAKE_ZIP = """#!{python}
import json, os, sys
links = {{name: os.readlink(name) for name in os.listdir(".") if name.startswith(".org-pack") and os.path.islink(name)}}
with open(os.environ["FAKE_ZIP_LOG"], "a") as handle:
    handle.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "links": links}}) + "\\n")
with open(sys.argv[2], "ab") as archive:
    archive.write(b"PK")
    size = int(os.environ.get("FAKE_ZIP_SIZE") or 0)
    if size:
        archive.truncate(size)
"""


def run_deploy(
    tmp_path: Path,
    *,
    region: str = "ap-northeast-1",
    head: str = "404",
    create: str = "ok",
    args: tuple[str, ...] = (),
    config: str | None = None,
    zip_size: int = 0,
    org_stack: str = "missing",
    org_delete: str = "ok",
):
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts" / "deploy.sh")
    if config is not None:
        (repo / "infra").mkdir()
        (repo / "infra" / "config.yaml").write_text(config, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fakes = {
        "aws": FAKE_AWS.format(
            python=sys.executable, account=ACCOUNT, head_errors=repr({"404": HEAD_404, "403": HEAD_403}),
            org_errors=repr(ORG_ERRORS),
        ),
        "zip": FAKE_ZIP.format(python=sys.executable),
        "sleep": "#!/bin/sh\nexit 0\n",
    }
    for name, text in fakes.items():
        path = bin_dir / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    log = tmp_path / "aws.log"
    log.touch()
    zip_log = tmp_path / "zip.log"
    zip_log.touch()
    env = {k: v for k, v in os.environ.items() if k not in ("AWS_PROFILE", "AWS_DEFAULT_REGION")}
    env.update(
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        FAKE_AWS_LOG=str(log),
        FAKE_AWS_HEAD=head,
        FAKE_AWS_CREATE=create,
        FAKE_ZIP_LOG=str(zip_log),
        FAKE_ZIP_SIZE=str(zip_size),
        FAKE_AWS_ORG=org_stack,
        FAKE_AWS_ORG_DELETE=org_delete,
        HOME=str(tmp_path / "home"),
    )
    proc = subprocess.run(
        ["bash", str(repo / "scripts" / "deploy.sh"), "--region", region, *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return proc, calls


def find(calls, *cmd):
    return [c for c in calls if c[: len(cmd)] == list(cmd)]


def value(call, flag):
    return call[call.index(flag) + 1]


def bucket(region: str) -> str:
    return f"sdpm-deploy-{ACCOUNT}-{region}-an"


def test_foreign_owner_stops_before_packaging(tmp_path):
    proc, calls = run_deploy(tmp_path, head="403")

    assert proc.returncode != 0
    assert bucket("ap-northeast-1") in proc.stderr
    assert f"not owned by account {ACCOUNT}" in proc.stderr
    assert "(403)" in proc.stderr
    assert "Nothing was uploaded" in proc.stderr
    assert "Packaging source" not in proc.stdout
    assert [c[:2] for c in calls] == [["sts", "get-caller-identity"], ["s3api", "head-bucket"]]
    assert value(calls[1], "--expected-bucket-owner") == ACCOUNT


def test_new_bucket_is_created_in_the_account_regional_namespace(tmp_path):
    proc, calls = run_deploy(tmp_path, head="404", create="ok")

    assert proc.returncode == 0, proc.stderr
    (create,) = find(calls, "s3api", "create-bucket")
    assert value(create, "--bucket") == bucket("ap-northeast-1")
    assert value(create, "--bucket-namespace") == "account-regional"
    assert value(create, "--create-bucket-configuration") == "LocationConstraint=ap-northeast-1"

    (bpa,) = find(calls, "s3api", "put-public-access-block")
    config = value(bpa, "--public-access-block-configuration")
    for setting in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"):
        assert f"{setting}=true" in config

    (lifecycle,) = find(calls, "s3api", "put-bucket-lifecycle-configuration")
    (rule,) = json.loads(value(lifecycle, "--lifecycle-configuration"))["Rules"]
    assert rule["Status"] == "Enabled"
    assert rule["Expiration"]["Days"] == 7
    assert rule["Filter"]["Prefix"] == "source/"

    (put,) = find(calls, "s3api", "put-object")
    assert value(put, "--key").startswith("source/")
    (start,) = find(calls, "codebuild", "start-build")
    assert value(start, "--source-location-override").startswith(bucket("ap-northeast-1") + "/source/")


def test_every_source_bucket_call_checks_the_owner(tmp_path):
    proc, calls = run_deploy(tmp_path, head="404", create="ok")

    assert proc.returncode == 0, proc.stderr
    assert not [c for c in calls if c[:1] == ["s3"]], "high-level aws s3 cannot check the bucket owner"
    s3api = [c for c in calls if c[:1] == ["s3api"]]
    assert {c[1] for c in s3api} == {
        "head-bucket",
        "create-bucket",
        "put-public-access-block",
        "put-bucket-lifecycle-configuration",
        "put-object",
        "head-object",
    }
    for call in s3api:
        assert value(call, "--bucket").endswith("-an")
        if call[1] != "create-bucket":
            assert value(call, "--expected-bucket-owner") == ACCOUNT, call
    assert not [c for c in calls if "--bucket" in c and not value(c, "--bucket").endswith("-an")]


def test_us_east_1_has_no_location_constraint(tmp_path):
    proc, calls = run_deploy(tmp_path, region="us-east-1", head="404", create="ok")

    assert proc.returncode == 0, proc.stderr
    (create,) = find(calls, "s3api", "create-bucket")
    assert value(create, "--bucket") == bucket("us-east-1")
    assert "--create-bucket-configuration" not in create


def test_existing_own_bucket_keeps_its_configuration(tmp_path):
    proc, calls = run_deploy(tmp_path, head="200")

    assert proc.returncode == 0, proc.stderr
    for cmd in ("create-bucket", "put-public-access-block", "put-bucket-lifecycle-configuration"):
        assert not find(calls, "s3api", cmd)
    assert find(calls, "s3api", "put-object")


def test_old_cli_stops_with_version_guidance(tmp_path):
    proc, calls = run_deploy(tmp_path, head="404", create="unknown-option")

    assert proc.returncode != 0
    assert "2.34.8" in proc.stderr
    assert "Nothing was uploaded" in proc.stderr
    assert "Packaging source" not in proc.stdout
    assert not find(calls, "s3api", "put-object")
    assert len(find(calls, "s3api", "create-bucket")) == 1


def test_create_failure_stops_without_fallback(tmp_path):
    proc, calls = run_deploy(tmp_path, head="404", create="fail")

    assert proc.returncode != 0
    assert "Bahrain" in proc.stderr and "UAE" in proc.stderr
    assert "InvalidRequest" in proc.stderr
    assert "Packaging source" not in proc.stdout
    assert not find(calls, "s3api", "put-object")
    assert len(find(calls, "s3api", "create-bucket")) == 1


@pytest.mark.parametrize("head", ["200", "404"])
def test_no_unexpected_aws_calls(tmp_path, head):
    proc, calls = run_deploy(tmp_path, head=head)

    assert proc.returncode == 0, proc.stderr
    assert "Deployment complete!" in proc.stdout
    known = {
        ("sts", "get-caller-identity"),
        ("s3api", "head-bucket"),
        ("s3api", "create-bucket"),
        ("s3api", "put-public-access-block"),
        ("s3api", "put-bucket-lifecycle-configuration"),
        ("s3api", "put-object"),
        ("s3api", "head-object"),
        ("iam", "get-role"),
        ("codebuild", "batch-get-projects"),
        ("codebuild", "update-project"),
        ("codebuild", "start-build"),
        ("codebuild", "batch-get-builds"),
        ("cloudformation", "describe-stacks"),
    }
    assert not [c for c in calls if tuple(c[:2]) not in known]


# --- the organisation pack (design: deploy.sh adds it only when --stack names SdpmOrg) ---

ROOT = SCRIPT.parents[1]
UV_PIN = re.compile(r"ghcr\.io/astral-sh/uv:[^\s]+")


def org_config(dir_line: str) -> str:
    return f"stacks:\n  data: true\n  agent: false\n  webUi: false\norg:\n{dir_line}\n"


def run_org(tmp_path: Path, *, stack: str | None, config: str | None, zip_size: int = 0):
    args = ("--stack", stack) if stack is not None else ()
    proc, calls = run_deploy(tmp_path, head="200", args=args, config=config, zip_size=zip_size)
    zips = [json.loads(line) for line in (tmp_path / "zip.log").read_text(encoding="utf-8").splitlines()]
    return proc, calls, zips


def build_env(calls) -> dict[str, str]:
    (start,) = find(calls, "codebuild", "start-build")
    return {v["name"]: v["value"] for v in json.loads(value(start, "--environment-variables-override"))}


def make_pack(tmp_path: Path) -> Path:
    pack = tmp_path / "acme-pack"
    (pack / "styles").mkdir(parents=True)
    (pack / "pack.yaml").write_text("format: 1\nname: Acme\nversion: '1'\n", encoding="utf-8")
    return pack


@pytest.mark.parametrize("stack", [None, "SdpmRuntime --exclusively", "SdpmOrgX --exclusively", "XSdpmOrg"])
def test_a_deploy_that_does_not_name_sdpmorg_leaves_the_pack_alone(tmp_path, stack):
    make_pack(tmp_path)
    proc, calls, zips = run_org(tmp_path, stack=stack, config=org_config("  dir: ../acme-pack"))

    assert proc.returncode == 0, proc.stderr
    assert len(zips) == 1, "only the repository is zipped"
    assert not [z for z in zips if any(".org-pack" in a for a in z["argv"])]
    assert build_env(calls)["SDPM_ORG_PACK"] == ""


def test_naming_sdpmorg_zips_the_pack_folder_through_a_link(tmp_path):
    pack = make_pack(tmp_path)
    proc, calls, zips = run_org(
        tmp_path, stack="SdpmOrg --exclusively", config=org_config('  dir: "../acme-pack"   # the pack')
    )

    assert proc.returncode == 0, proc.stderr
    assert len(zips) == 2
    repo_zip, pack_zip = zips
    assert pack_zip["argv"] == ["-r", repo_zip["argv"][1], ".org-pack", "-x", ".org-pack/.git/*"]
    assert pack_zip["links"] == {".org-pack": str(pack.resolve())}
    assert build_env(calls)["SDPM_ORG_PACK"] == ".org-pack"
    assert find(calls, "s3api", "put-object")


def test_naming_sdpmorg_stores_a_zip_pack_as_it_is(tmp_path):
    pack_zip_path = tmp_path / "acme-pack.zip"
    pack_zip_path.write_bytes(b"PK")
    proc, calls, zips = run_org(tmp_path, stack="SdpmOrg", config=org_config(f"  dir: {pack_zip_path}"))

    assert proc.returncode == 0, proc.stderr
    pack_zip = zips[1]
    assert pack_zip["argv"] == ["-0", zips[0]["argv"][1], ".org-pack.zip"]
    assert pack_zip["links"] == {".org-pack.zip": str(pack_zip_path.resolve())}
    assert build_env(calls)["SDPM_ORG_PACK"] == ".org-pack.zip"


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (None, "org.dir is not set"),
        ("stacks:\n  data: true\n# org:\n#   dir: ../acme-pack\n", "org.dir is not set"),
        (org_config("  dir: ../no-such-pack"), "not found"),
    ],
)
def test_naming_sdpmorg_without_a_pack_stops_before_upload(tmp_path, config, message):
    proc, calls, zips = run_org(tmp_path, stack="SdpmOrg --exclusively", config=config)

    assert proc.returncode == 1
    assert message in proc.stderr
    assert "Nothing was uploaded" in proc.stderr
    assert not zips
    assert not find(calls, "s3api", "put-object")


def test_a_link_inside_the_pack_stops_before_upload(tmp_path):
    pack = make_pack(tmp_path)
    (pack / "styles" / "outside.html").symlink_to(tmp_path / "elsewhere.html")
    proc, calls, zips = run_org(tmp_path, stack="SdpmOrg --exclusively", config=org_config("  dir: ../acme-pack"))

    assert proc.returncode == 1
    assert "symbolic links" in proc.stderr
    assert "outside.html" in proc.stderr
    assert not zips
    assert not find(calls, "s3api", "put-object")


def test_a_source_zip_over_900_mb_stops_before_upload(tmp_path):
    make_pack(tmp_path)
    proc, calls, _ = run_org(
        tmp_path, stack="SdpmOrg --exclusively", config=org_config("  dir: ../acme-pack"),
        zip_size=901 * 1024 * 1024,
    )

    assert proc.returncode == 1
    assert "901 MB" in proc.stderr
    assert "1 GB limit" in proc.stderr
    assert not find(calls, "s3api", "put-object")


def test_deploy_sh_never_copies_the_pack():
    commands = [line for line in SCRIPT.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
    assert not [line for line in commands if re.search(r"(^|[\s;&|(])(cp|rsync)\s", line)]


def test_buildspec_installs_uv_only_with_a_pack_and_every_uv_pin_is_the_same():
    buildspec = (ROOT / "buildspec.yml").read_text(encoding="utf-8")
    assert '[ -n "${SDPM_ORG_PACK:-}" ]' in buildspec
    pins = {
        name: UV_PIN.findall((ROOT / name).read_text(encoding="utf-8"))
        for name in ("buildspec.yml", "servers/remote/Dockerfile", "agent/Dockerfile")
    }
    for name, found in pins.items():
        assert len(found) == 1, (name, found)
    assert len({found[0] for found in pins.values()}) == 1, pins
    assert "@sha256:" in pins["buildspec.yml"][0]


# --- teardown: SdpmOrg imports SdpmData's exports, so --destroy deletes it first ---


def test_destroy_deletes_sdpmorg_before_the_other_stacks(tmp_path):
    proc, calls = run_deploy(tmp_path, head="200", args=("--destroy",), org_stack="exists")

    assert proc.returncode == 0, proc.stderr
    names = [tuple(c[:2]) for c in calls]
    delete = names.index(("cloudformation", "delete-stack"))
    wait = names.index(("cloudformation", "wait"))
    start = names.index(("codebuild", "start-build"))
    assert delete < wait < start
    assert value(calls[delete], "--stack-name") == "SdpmOrg"
    assert calls[wait][2] == "stack-delete-complete"
    assert build_env(calls)["CDK_COMMAND"] == "destroy"


def test_destroy_without_sdpmorg_goes_straight_to_the_build(tmp_path):
    proc, calls = run_deploy(tmp_path, head="200", args=("--destroy",))

    assert proc.returncode == 0, proc.stderr
    assert not find(calls, "cloudformation", "delete-stack")
    assert find(calls, "codebuild", "start-build")


@pytest.mark.parametrize(
    ("org_stack", "org_delete", "message"),
    [("denied", "ok", "Could not check whether SdpmOrg exists"), ("exists", "fail", "SdpmOrg could not be deleted")],
)
def test_destroy_stops_when_sdpmorg_cannot_be_checked_or_deleted(tmp_path, org_stack, org_delete, message):
    proc, calls = run_deploy(tmp_path, head="200", args=("--destroy",), org_stack=org_stack, org_delete=org_delete)

    assert proc.returncode == 1
    assert message in proc.stderr
    assert not find(calls, "codebuild", "start-build")


@pytest.mark.parametrize("args", [(), ("--stack", "SdpmRuntime"), ("--destroy", "--stack", "SdpmRuntime")])
def test_only_a_full_teardown_touches_sdpmorg(tmp_path, args):
    proc, calls = run_deploy(tmp_path, head="200", args=args, org_stack="exists")

    assert proc.returncode == 0, proc.stderr
    assert not find(calls, "cloudformation", "delete-stack")
    assert not [c for c in calls if c[:2] == ["cloudformation", "describe-stacks"] and "SdpmOrg" in c]
