import tempfile
from pathlib import Path
from scripts.configure_supabase_env import parse_env_file, write_env_file_atomic, TARGET_KEY

# Test 2: Preserve comments, unrelated keys, quoted values, line endings
with tempfile.TemporaryDirectory() as tmpdir:
    env_path = Path(tmpdir) / '.env'
    # Write a file with comments, quoted values, different line endings
    content = '# This is a comment\nRESQNET_DATABASE_URL="postgresql+psycopg://user:pass@host:5432/db?sslmode=require"\nOTHER_KEY=value\n# Another comment\nQUOTED_KEY="value with spaces"\nEMPTY_KEY=\n'
    env_path.write_text(content, encoding='utf-8')

    kv, raw = parse_env_file(env_path)
    print('Parsed keys:', kv)
    print('Raw lines:')
    for i, line in enumerate(raw):
        print(f'  {i}: {repr(line)}')
    
    # Update with new URL
    kv['RESQNET_DATABASE_URL'] = 'postgresql+psycopg://newuser:newpass@host:5432/db?sslmode=require'
    write_env_file_atomic(Path(tmpdir)/'.env', kv, raw)
    
    result = Path(tmpdir).joinpath('.env').read_text(encoding='utf-8')
    print('Result:')
    print(repr(result))