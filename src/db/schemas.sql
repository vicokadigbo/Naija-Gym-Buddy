create extension if not exists "pgcrypto";

create table if not exists public.customers (
  id uuid primary key default gen_random_uuid(),
  auth_user_id uuid unique,
  display_name text,
  email text,
  timezone text default 'Africa/Lagos',
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create table if not exists public.user_profiles (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  fitness_goal text,
  experience_level text,
  workout_days_per_week int check (workout_days_per_week between 0 and 7),
  preferred_workout_location text,
  diet_preference text,
  allergies_or_restrictions text[],
  notes text,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  unique(customer_id)
);

create table if not exists public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'system', 'tool')),
  content text not null,
  intent text,
  created_at timestamptz default now(),
  expires_at timestamptz default (now() + interval '7 days')
);

create index if not exists chat_messages_customer_created_idx
on public.chat_messages (customer_id, created_at desc);

create table if not exists public.user_memory (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  memory_type text not null,
  summary text not null,
  importance int default 1 check (importance between 1 and 5),
  created_at timestamptz default now(),
  expires_at timestamptz default (now() + interval '7 days')
);

create index if not exists user_memory_customer_idx
on public.user_memory (customer_id, expires_at);

create table if not exists public.food_logs (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  meal_time timestamptz default now(),
  raw_meal_text text not null,
  parsed_items jsonb not null,
  total_calories_estimate numeric,
  protein_g numeric,
  carbs_g numeric,
  fat_g numeric,
  confidence text check (confidence in ('low', 'medium', 'high')),
  estimate_notes text,
  created_at timestamptz default now()
);

create index if not exists food_logs_customer_meal_time_idx
on public.food_logs (customer_id, meal_time desc);

create table if not exists public.diet_suggestions (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  request_text text not null,
  suggestion jsonb not null,
  reasoning_summary text,
  created_at timestamptz default now()
);

create index if not exists diet_suggestions_customer_created_idx
on public.diet_suggestions (customer_id, created_at desc);

create table if not exists public.workout_plans (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  goal text,
  days_per_week int check (days_per_week between 1 and 7),
  experience_level text,
  plan jsonb not null,
  is_active boolean default true,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create index if not exists workout_plans_customer_created_idx
on public.workout_plans (customer_id, created_at desc);

create table if not exists public.workout_logs (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id) on delete cascade,
  workout_plan_id uuid references public.workout_plans(id) on delete set null,
  workout_date date default current_date,
  workout_type text,
  completed boolean default false,
  energy_level int check (energy_level between 1 and 5),
  soreness_level int check (soreness_level between 1 and 5),
  feedback text,
  created_at timestamptz default now()
);

create index if not exists workout_logs_customer_date_idx
on public.workout_logs (customer_id, workout_date desc);

create table if not exists public.tool_calls (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid references public.customers(id) on delete cascade,
  tool_name text not null,
  input_json jsonb not null,
  output_json jsonb,
  status text default 'success' check (status in ('success', 'failed')),
  error_message text,
  created_at timestamptz default now()
);

create index if not exists tool_calls_customer_created_idx
on public.tool_calls (customer_id, created_at desc);

create table if not exists public.food_reference_cache (
  id uuid primary key default gen_random_uuid(),
  normalized_food_name text not null,
  aliases text[],
  country_context text default 'Nigeria',
  default_portion text,
  calories_estimate numeric,
  protein_g numeric,
  carbs_g numeric,
  fat_g numeric,
  source text,
  confidence text check (confidence in ('low', 'medium', 'high')),
  notes text,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  unique (normalized_food_name, country_context)
);

insert into public.food_reference_cache
(normalized_food_name, aliases, country_context, default_portion, calories_estimate, protein_g, carbs_g, fat_g, source, confidence, notes)
values
('eba', array['garri swallow'], 'Nigeria', '1 medium wrap', 200, 1, 48, 0, 'manual_estimate', 'medium', 'Estimate varies by wrap size.'),
('egusi soup', array['egusi'], 'Nigeria', '1 medium serving', 350, 15, 12, 25, 'manual_estimate', 'medium', 'Oil and meat/fish content can change calories heavily.'),
('jollof rice', array['party jollof'], 'Nigeria', '1 cup', 300, 6, 50, 8, 'manual_estimate', 'medium', 'Calories vary based on oil and portion size.'),
('fried rice', array['nigerian fried rice'], 'Nigeria', '1 cup', 330, 7, 48, 11, 'manual_estimate', 'medium', 'Calories vary based on oil and meat additions.'),
('moi moi', array['moin moin'], 'Nigeria', '1 wrap or small bowl', 250, 14, 25, 10, 'manual_estimate', 'medium', 'Calories vary based on oil, egg, and fish.'),
('akara', array['bean cake'], 'Nigeria', '1 medium ball', 90, 4, 8, 5, 'manual_estimate', 'medium', 'Deep frying changes calorie content.'),
('suya', array['beef suya'], 'Nigeria', '1 small serving', 300, 28, 5, 18, 'manual_estimate', 'medium', 'Calories vary by oil, cut of beef, and portion.'),
('boiled plantain', array['ripe plantain'], 'Nigeria', '1 medium plantain', 220, 2, 57, 0, 'manual_estimate', 'medium', 'Depends on size and ripeness.')
on conflict (normalized_food_name, country_context) do nothing;
