{#- One `### <Type>` block per type, each fragment's text exactly as written. -#}
{%- for section in sections %}
{%- for category in definitions if category in sections[section] %}

### {{ definitions[category]['name'] }}

{% for text in sections[section][category] -%}
{{ text }}
{% endfor %}
{%- endfor %}
{%- endfor %}
{#- A blank line before the release below. #}
{{ "\n" }}
