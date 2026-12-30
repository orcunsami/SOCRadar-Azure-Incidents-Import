# tests/

Template checks that run in CI, plus one script that measures the live SOCRadar API.
Nothing here deploys anything to Azure.

## Template checks (CI)

`.github/workflows/template-checks.yml` runs all of these on every push and PR. They read the
templates and fail on a contract that no ARM validation can see, because ARM validates JSON
shape and never runs a workflow action.

| Check | What it pins |
|---|---|
| `../tools/check_expressions.py` | Every Logic App expression parses, and its function calls exist |
| `../tools/check_template_drift.py` | The standalone playbooks have not fallen behind `azuredeploy.json` |
| `../tools/check_analytic_rules.py` | The shipped analytic rules are well formed |
| `test_checkpoint.py` | The import window comes from the storage checkpoint, not from incident titles: the account's name and security properties, the role assignment's scope, the GET/PUT headers Table Storage requires, and that the checkpoint is written only after a complete read |
| `../tools/check_commit_hygiene.sh` | Before pushing: fails when a commit message in `master..HEAD` carries a company id, a workspace or resource group name, an alarm id or a tool signature. Runs in CI too; `--msg-file` makes it a `commit-msg` hook |
| `test_daily_rescan.py` | The shipped lookback expression, evaluated at fixed clock times: once a day after 09:00 UTC it reaches back 5 days, otherwise the gap since the last run, never past 7 days; no parameter exposes it; every SOCRadar call sends a User-Agent |
| `test_ioc_query_size.py` | The indicator query carries at most 300,000 bytes of the alarm, keeps small alarms whole and never reports a cut indicator |
| `mutate_ioc_query_size.py` | Breaks that query in 5 ways in both template copies; the test must fail each one |
| `test_lookback_bounds.py` | `InitialLookbackMinutes` is bounded 10 to 10080 in the combined template and the standalone import playbook, the default sits inside, and 10080 is the clamp in `Determine_Lookback` |
| `mutate_lookback_bounds.py` | Moves each bound and the clamp in both template copies (6 mutations); the bounds test must fail each one |
| `test_no_writeback.py` | The deployable template carries one Logic App, every call to SOCRadar is a GET, and no write-back string is left in any template |
| `../tools/check_parent_subset.py` | Every template is the parent repo's template at `PARENT_SHA` minus the documented differences, so a hand edit or a stale copy shows up |
| `test_deployment_form.py` | Import form outputs match the ARM parameters, status defaults and schedule choices |
| `test_management_base_url.py` | No template hardcodes the public-cloud ARM host |
| `test_hunting_queries.py` | Every column the hunting queries read is one the deployment creates |
| `test_cross_rg_roles.py` | The cross-RG nested role assignments grant the import identity the same elevated role the same-RG path grants, so IoC enrichment does not silently 403 when the workspace lives in another resource group |
| `test_checkpoint_window.py` and `test_capped_pagination.py` | Capped scans preserve their original window and stop before the Logic App run limit |
| `test_alarm_write_failure.py` | Failed AlertBacked row writes hold the checkpoint for retry |
| `test_alarm_field_loss.py` and `test_alarm_row_size.py` | DCR transforms retain alarm fields and bound rows before ingestion |
| `test_import_filters.py` and `test_onhold_rules.py` | Selected statuses, including On Hold, match Import and analytics behavior |
| `test_import_daily_hour.py` | Supported daily schedules survive redeployment and use the configured time zone |
| `test_import_integrity.py` | The import cannot lose alarms or duplicate incidents silently |
| `test_incident_dedup.py` | Every `SecurityIncident` query collapses to the newest version of each incident |
| `test_incident_dedup_projection.py` | The existing-incident page is projected to the fields its consumers read |
| `test_domain_tld_whitelist.py` | Domain entities are matched against real country codes, not any two letters |
| `test_alert_backed_mode.py` | Alert-backed mode: rule limits, import cap and checkpoint |
| `test_query_logic.py` | The volume-spike rule, the not-yet-closed query and the Alarm Overview query do what the README says |
| `test_description_markdown.py` | The incident description is markdown-safe text plus a content table, capped after escaping |
| `test_alarm_link_format.py` | The View in SOCRadar link is built in one live shape in the templates, the analytic rule and the KQL file |

Run them all locally:

```
for f in tools/check_*.py tests/test_*.py; do python3 "$f" || break; done
```

## Live API measurement

## check_alarm_severity.py

Answers one question: what severities do real alarms actually carry, and how
big are they. Used to decide whether the analytic rules in `Analytic Rules/`
can ever fire on real data, and whether the import playbook's page size is
safe.

```
export SOCRADAR_API_KEY=...
export SOCRADAR_COMPANY_ID=...
python3 check_alarm_severity.py --days 30
```

Writes a JSON report next to the script. That report is gitignored
(`tests/*.json`) because it can contain live alarm data.

### 2026-08-19 finding (preprod tenant, last 30 days, 803 alarms)

- severity: MEDIUM 98.8%, CRITICAL 0.7%, HIGH 0.2%, LOW 0.2%. HIGH/CRITICAL
  exist, just rare - the analytic rule was never proven firing because our
  test window (408 alarms) happened to contain none.
- size: average alarm 251 KB, largest 1264 KB. A single 100-alarm API page is
  8.7-34.2 MB. This is independent of the K4 fix (raw accumulation across
  pages) - it is the size of one page, one HTTP action call.
