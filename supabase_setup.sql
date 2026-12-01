create extension if not exists vector;
create table modules (id uuid primary key default gen_random_uuid(), name text, subject text, class_name text, file_url text, language text, total_pages int, created_at timestamptz default now());
create table module_chunks (id uuid primary key default gen_random_uuid(), module_id uuid references modules(id) on delete cascade, content text, chunk_index int, embedding vector(768), created_at timestamptz default now());
create or replace function match_chunks(query_embedding vector(768), match_count int, filter_module_id uuid default null)
returns table(id uuid, module_id uuid, module_name text, content text, chunk_index int, similarity float)
language sql stable as $$
  select mc.id, mc.module_id, m.name as module_name, mc.content, mc.chunk_index, 1 - (mc.embedding <=> query_embedding) as similarity
  from module_chunks mc join modules m on m.id = mc.module_id
  where (filter_module_id is null or mc.module_id = filter_module_id)
  order by mc.embedding <=> query_embedding limit match_count;
$$;