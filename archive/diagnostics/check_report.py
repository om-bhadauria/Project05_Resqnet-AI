import re

with open('docs/supabase_schema_migration_phase3_report.md', 'r', encoding='utf-8') as f:
    content = f.read()

issues = []

# Check Current HEAD
for line in content.split('\n'):
    if 'Current HEAD' in line:
        print(f'Current HEAD line: {line.strip()}')
        if 'a57bbc2' in line and 'eb09d3f' not in line:
            issues.append(f'Stale Current HEAD: {line.strip()}')

# Check for 'never accessed' claim
if 'never accessed' in content.lower() or 'never been accessed' in content.lower():
    issues.append('Contains "never accessed" claim')

# Check for eight new regression tests
if 'eight' in content.lower() and 'regression test' in content.lower():
    issues.append('May claim eight regression tests')

# Check for stale HEAD references in Current HEAD field
for i, line in enumerate(content.split('\n'), 1):
    if 'Current HEAD' in line and 'a57bbc2' in line and 'eb09d3f' not in line:
        issues.append(f'Stale HEAD at line {i}: {line.strip()}')

# Check SQLite access claim
if 'never accessed' in content.lower():
    issues.append('SQLite never accessed claim found')

# Check for eight regression tests claim
if 'eight new regression test' in content.lower() or 'eight regression test' in content.lower() or 'eight newly added' in content.lower():
    issues.append('Claims eight new regression tests')

print('Issues found:', len(issues))
for issue in issues:
    print(f'  - {issue}')

if not issues:
    print('No stale references found!')