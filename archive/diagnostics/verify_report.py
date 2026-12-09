with open('docs/supabase_schema_migration_phase3_report.md', 'r', encoding='utf-8') as f:
    content = f.read()

print('=== VERIFICATION OF SIX CORRECTIONS ===')
print()

# 1. Current HEAD
print('1. Current HEAD:')
for line in content.split('\n'):
    if 'Current HEAD' in line:
        print(f'   {line.strip()}')
        if 'eb09d3f' in line:
            print('   PASS')
        else:
            print('   FAIL')

# 2. Commit history
print()
print('2. Commit history:')
for line in content.split('\n'):
    if 'Previous Commit' in line or 'Intermediate Commit' in line or 'Previous Release Commit' in line:
        print(f'   {line.strip()}')

# 3. Regression test count
print()
print('3. Regression test count references:')
found_eight = False
found_seven = False
for i, line in enumerate(content.split('\n'), 1):
    if 'eight' in line.lower() and 'regression' in line.lower():
        print(f'   Line {i}: {line.strip()} - STALE')
        found_eight = True
    if 'seven' in line.lower() and 'regression' in line.lower():
        print(f'   Line {i}: {line.strip()} - CORRECT')
        found_seven = True
if not found_eight and not found_seven:
    print('   No explicit "seven" or "eight" regression test count found')

# 4. SQLite wording
print()
print('4. SQLite access wording:')
for i, line in enumerate(content.split('\n'), 1):
    if 'sqlite' in line.lower() and ('read' in line.lower() or 'access' in line.lower() or 'hashing' in line.lower()):
        print(f'   Line {i}: {line.strip()}')

# 5. Alembic head
print()
print('5. Alembic head:')
for i, line in enumerate(content.split('\n'), 1):
    if 'cdc98fdc5093' in line:
        print(f'   Line {i}: {line.strip()[:100]}')

# 6. No live Supabase claims
print()
print('6. No live Supabase claims:')
for i, line in enumerate(content.split('\n'), 1):
    if 'no actual supabase' in line.lower() or 'no real supabase' in line.lower() or 'not certified' in line.lower():
        print(f'   Line {i}: {line.strip()}')

# 7. Stale references check
print()
print('7. Stale reference check:')
issues = []
if 'a57bbc2' in content and 'Current HEAD' in content:
    for i, line in enumerate(content.split('\n'), 1):
        if 'Current HEAD' in line and 'a57bbc2' in line:
            issues.append(f'Stale Current HEAD at line {i}: {line.strip()}')
if 'never accessed' in content.lower() and 'sqlite' in content.lower():
    for i, line in enumerate(content.split('\n'), 1):
        if 'sqlite' in line.lower() and 'never' in line.lower():
            issues.append(f'SQLite never accessed at line {i}: {line.strip()}')
if 'eight' in content.lower() and 'regression test' in content.lower():
    for i, line in enumerate(content.split('\n'), 1):
        if 'eight' in line.lower() and 'regression' in line.lower():
            issues.append(f'Eight regression tests at line {i}: {line.strip()}')

if issues:
    for issue in issues:
        print(f'   ISSUE: {issue}')
else:
    print('   No stale references found')