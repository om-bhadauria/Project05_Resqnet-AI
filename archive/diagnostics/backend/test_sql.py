import re

with open('scripts/supabase_preflight.py', 'r') as f:
    content = f.read()

# Find all text(...) calls
sql_pattern = r'text\([\'\"]([^\'\"]+)[\'\"]\)'
matches = re.findall(sql_pattern, content)
for i, match in enumerate(matches, 1):
    print(f'{i}. {match}')

print()
print('Total SQL statements:', len(matches))