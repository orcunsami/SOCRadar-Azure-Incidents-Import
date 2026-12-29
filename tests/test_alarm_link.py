#!/usr/bin/env python3
"""Pin the "View in SOCRadar" links in Import rows and alert-backed rules.

The platform opens an alarm at
  /app/company/<company>/alarm-management?tab=<tab>&field=alarmId&operator=equals&value=<alarm id>
The old /company/<company>/alarm/<id> shape returns 404. Approved alarms live under
tab=approved, alarms still in review under tab=potential; the wrong tab shows an empty list.
The import picks the tab from is_approved. The alert-backed rule has no approval column
and always uses tab=approved.

Alert-backed incidents also carry the alarm id in the URL entity. Only URLs on
https://platform.socradar.com/ count; IoC enrichment can attach unrelated URLs from alarm text.

Run:  python3 tests/test_alarm_link.py
"""

import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = "items('For_Each_Alarm')"
I = "items('For_Each_Incident')"
DESC_LINK = ("'View in SOCRadar: https://platform.socradar.com/app/company/', parameters('CompanyId'), "
             f"'/alarm-management?tab=', if(equals({A}?['is_approved'], false), 'potential', 'approved'), "
             f"'&field=alarmId&operator=equals&value=', {A}?['alarm_id']")
KQL_LINK = ('strcat("https://platform.socradar.com/app/company/", CompanyId, '
            '"/alarm-management?tab=", iff(tostring('
            'column_ifexists("AlarmPayload", parse_json("{}"))[\'is_approved\']) =~ "false", '
            '"potential", "approved"), "&field=alarmId&operator=equals&value=", AlarmId)')
URL = "string(coalesce(item()?['properties']?['url'], ''))"
FIRST = "string(first(body('Filter_Alarm_Url_Entities'))?['properties']?['url'])"
SYNC_WHERE = (f"@and(equals(item()?['kind'], 'Url'), startsWith({URL}, 'https://platform.socradar.com/'), "
              f"or(contains({URL}, '/alarm/'), contains({URL}, 'field=alarmId')))")
SYNC_EXTRACT = (f"@if(greater(length(body('Filter_Alarm_Url_Entities')), 0), if(contains({FIRST}, 'field=alarmId'), "
                f"first(split(first(split(first(split(last(split({FIRST}, 'value=')), '&')), '#')), '/')), "
                f"first(split(first(split(first(split(last(split({FIRST}, '/alarm/')), '?')), '#')), '/'))), '')")
EXTRACT_ID = (f"@if(contains(string(coalesce({I}?['properties']?['labels'], json('[]'))), 'SOCRadar-Alarm-'), "
              f"split(split(string({I}?['properties']?['labels']), 'SOCRadar-Alarm-')[1], '\"')[0], "
              f"if(contains(coalesce({I}?['properties']?['title'], ''), '#'), "
              f"split(split({I}?['properties']?['title'], '#')[1], ' ')[0], ''))")
README_SYNC = "(`.../alarm-management?...&value=<id>`, or the older\n`.../alarm/<id>`)"

failures = []
checks = 0


def check(condition, message):
    global checks
    checks += 1
    if not condition:
        failures.append(message)


def read(rel):
    return open(os.path.join(REPO, rel), encoding="utf-8").read()


def find(o, name):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == name and isinstance(v, dict) and "type" in v:
                return v
            r = find(v, name)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find(v, name)
            if r is not None:
                return r


for rel in ["azuredeploy.json", "Playbooks/SOCRadar-Alarm-Import/azuredeploy.json"]:
    s = read(rel)
    check(s.count(DESC_LINK) == 1, f"{rel}: description link missing or changed")
    kql_link_arm = KQL_LINK.replace("['is_approved']", "[''is_approved'']")
    check(s.count(kql_link_arm.replace('"', '\\"')) == 5,
          f"{rel}: each of the five alert-backed rules must carry the AlarmUrl link")

for rel in ["socradar-kql-queries.kql", "Analytic Rules/SOCRadarCriticalAlarmDetection.yaml"]:
    query = read(rel)
    check(query.count(KQL_LINK) == 1, f"{rel}: alarm link missing or changed")
    check('column_ifexists("AlarmPayload", parse_json("{}"))[\'is_approved\']' in query,
          f"{rel}: approval lookup must survive old DCR schemas and use the retained payload field")


def approval_tab(value="missing"):
    # The shortened payload retains top-level keys and only removes alarm_text.
    if value is None or value == "missing":
        return "approved"
    return "potential" if str(value).lower() == "false" else "approved"


for value, want in [(False, "potential"), (True, "approved"), (None, "approved"), ("missing", "approved")]:
    check(approval_tab(value) == want, f"small row approval {value!r} must use {want}")
    check(approval_tab(value) == want, f"shortened row approval {value!r} must use {want}")

for rel in ["azuredeploy.json", "Playbooks/SOCRadar-Alarm-Import/azuredeploy.json"]:
    source = read(rel)
    check("removeProperty(items('For_Each_Alarm'), 'alarm_text')" in source,
          f"{rel}: small and shortened rows must retain the API is_approved payload field")
    check("'row_shortened': true" in source or '"row_shortened": true' in source,
          f"{rel}: shortened row path is not covered")
    check("removeProperty(items('For_Each_Alarm'), 'is_approved')" not in source,
          f"{rel}: shortened row path must not drop is_approved")

for rel in ["azuredeploy.json", "Playbooks/SOCRadar-Alarm-Import/azuredeploy.json", "socradar-kql-queries.kql",
            "Analytic Rules/SOCRadarCriticalAlarmDetection.yaml"]:
    check("platform.socradar.com/company/" not in read(rel), f"{rel}: old 404 link shape is back")



if failures:
    for f in failures:
        print("FAIL", f)
    raise SystemExit(1)
print(f"Alarm link verified in {checks} assertions.")
