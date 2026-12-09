import os
migration_dir = 'migrations/versions'
files = [f for f in os.listdir(migration_dir) if f.endswith('.py') and not f.startswith('__')]
print('Migration files:')
for f in sorted(files):
    path = os.path.join(migration_dir, f)
    with open(path, 'r') as fp:
        content = fp.read()
        for line in content.split('\n'):
            if line.startswith('revision ='):
                rev = line.split('=')[1].strip().strip('"\'')
                print(f'  {f}: revision = {rev}')
                break