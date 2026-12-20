// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Where the organisation pack is, and how synth builds it.
 *
 * The checks and the build are the Python implementation in sdpm.knowledge.orgpack, run
 * through uv from this repository, so a deploy checks a pack exactly as `sdpm org check`
 * and a local install do.
 */

import { execFileSync } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

/** The repository root (infra/ is one level below it). Relative pack paths start here. */
export const REPO_ROOT = path.resolve(__dirname, "../..");

/** Checks the pack folder or .zip `src` and writes the built pack into the empty folder `out`. */
export type BuildOrgPack = (src: string, out: string) => void;

/**
 * Runs `python -m sdpm.knowledge.orgpack build <src> <out>` with uv. The build's stderr
 * (every problem and notice) goes straight to the deployer's terminal, and its one-line
 * summary on stdout is written there too. Throws when the pack does not pass, so synth
 * stops before anything is uploaded; notices do not stop it.
 */
export const buildOrgPack: BuildOrgPack = (src, out) => {
  const args = [
    "run", "--frozen", "--project", REPO_ROOT, "--package", "sdpm-skill",
    "python", "-m", "sdpm.knowledge.orgpack", "build", src, out,
  ];
  let output: string;
  try {
    output = execFileSync("uv", args, { cwd: REPO_ROOT, encoding: "utf-8", stdio: ["ignore", "pipe", "inherit"] });
  } catch (error) {
    const failure = error as NodeJS.ErrnoException & { status?: number | null; stdout?: string };
    if (failure.code === "ENOENT") {
      throw new Error("uv is required to build the organisation pack (https://docs.astral.sh/uv/)");
    }
    const details = failure.stdout?.trim();
    throw new Error(
      `The organisation pack ${src} did not pass its checks (exit ${failure.status ?? "unknown"}); ` +
      "the problems are printed above." + (details ? `\n${details}` : ""),
    );
  }
  if (output.trim()) {
    process.stderr.write(output.endsWith("\n") ? output : `${output}\n`);
  }
};

/** The environment variables resolveOrgPackPath reads. */
export interface OrgPackEnv {
  CODEBUILD_BUILD_ID?: string;
  SDPM_ORG_PACK?: string;
}

/**
 * The pack's absolute path, or undefined when there is no pack (then there is no SdpmOrg).
 *
 * - In CodeBuild (CODEBUILD_BUILD_ID is set) only SDPM_ORG_PACK counts: org.dir in the
 *   source zip's config.yaml points outside the repository, which CodeBuild does not have.
 * - Elsewhere SDPM_ORG_PACK, when set, wins over org.dir.
 * - An empty SDPM_ORG_PACK means no pack, even when org.dir is set
 *   (`SDPM_ORG_PACK= cdk deploy --all` leaves the pack alone).
 * - A relative path starts at the repository root; `~` is the home folder.
 *
 * Throws when the path is given but is neither a folder nor a .zip file.
 */
export function resolveOrgPackPath(
  orgDir: unknown,
  env: OrgPackEnv,
  repoRoot: string = REPO_ROOT,
): string | undefined {
  let source: string;
  let value: string | undefined;
  if (env.CODEBUILD_BUILD_ID !== undefined || env.SDPM_ORG_PACK !== undefined) {
    source = "SDPM_ORG_PACK";
    value = env.SDPM_ORG_PACK;
  } else {
    source = "org.dir";
    if (orgDir !== undefined && orgDir !== null && typeof orgDir !== "string") {
      throw new Error("Config error: org.dir must be the path of a folder or a .zip file.");
    }
    value = orgDir ?? undefined;
  }
  if (value === undefined || value.trim() === "") {
    return undefined;
  }
  let given = value.trim();
  if (given === "~" || given.startsWith("~/")) {
    given = path.join(os.homedir(), given.slice(1));
  }
  const resolved = path.resolve(repoRoot, given);
  let stat: fs.Stats | undefined;
  try {
    stat = fs.statSync(resolved);
  } catch {
    stat = undefined;
  }
  const isZip = !!stat?.isFile() && resolved.toLowerCase().endsWith(".zip");
  if (!stat?.isDirectory() && !isZip) {
    throw new Error(`Config error: ${source} "${resolved}" is not a folder or a .zip file.`);
  }
  return resolved;
}
