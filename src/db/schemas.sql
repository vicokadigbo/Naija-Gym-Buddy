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
('jollof rice', array['party jollof', 'rice'], 'Nigeria', '1 cup', 300, 6, 50, 8, 'manual_estimate', 'medium', 'Calories vary based on oil and portion size.'),
('fried rice', array['nigerian fried rice'], 'Nigeria', '1 cup', 330, 7, 48, 11, 'manual_estimate', 'medium', 'Calories vary based on oil and meat additions.'),
('moi moi', array['moin moin'], 'Nigeria', '1 wrap or small bowl', 250, 14, 25, 10, 'manual_estimate', 'medium', 'Calories vary based on oil, egg, and fish.'),
('akara', array['bean cake', 'bean cakes', 'kosai'], 'Nigeria', '1 medium ball', 90, 4, 8, 5, 'manual_estimate', 'medium', 'Deep frying changes calorie content.'),
('suya', array['beef suya'], 'Nigeria', '1 small serving', 300, 28, 5, 18, 'manual_estimate', 'medium', 'Calories vary by oil, cut of beef, and portion.'),
('boiled plantain', array['ripe plantain', 'plantain'], 'Nigeria', '1 medium plantain', 220, 2, 57, 0, 'manual_estimate', 'medium', 'Depends on size and ripeness.'),
('beans', array['ewa', 'beans porridge'], 'Nigeria', '1 plate', 300, 15, 45, 6, 'manual_estimate', 'medium', 'Calories vary based on oil and additions.'),
('yam', array['boiled yam'], 'Nigeria', '1 serving', 230, 3, 54, 0, 'manual_estimate', 'medium', 'Calories vary by serving size.'),
('beef', array['meat'], 'Nigeria', '1 piece', 90, 10, 0, 5, 'manual_estimate', 'medium', 'Calories vary by cut and size.'),
('chicken', array['chicken piece'], 'Nigeria', '1 piece', 180, 22, 0, 10, 'manual_estimate', 'medium', 'Calories vary by cut, size, skin, and cooking method.'),
('fish', array['tilapia', 'mackerel'], 'Nigeria', '1 piece', 120, 20, 0, 4, 'manual_estimate', 'medium', 'Calories vary by fish type and size.'),
('egg', array['boiled egg'], 'Nigeria', '1 egg', 75, 6, 1, 5, 'manual_estimate', 'medium', 'Estimate for one medium egg.'),
('amala', array['yam flour swallow'], 'Nigeria', '1 medium wrap', 350, 8, 75, 2, 'manual_estimate', 'medium', 'Density varies by water content.'),
('pounded yam', array['iyan'], 'Nigeria', '1 medium wrap', 340, 5, 75, 1, 'manual_estimate', 'medium', 'Pure carbohydrate source; portion size matters.'),
('fufu', array['cassava fufu', 'akpu'], 'Nigeria', '1 medium wrap', 320, 2, 78, 1, 'manual_estimate', 'medium', 'Fermented cassava starch; calories vary by wrap size.'),
('semovita', array['semolina'], 'Nigeria', '1 medium wrap', 360, 10, 72, 2, 'manual_estimate', 'medium', 'Processed wheat swallow; calories vary by wrap size.'),
('tuwo shinkafa', array['rice swallow'], 'Nigeria', '1 medium wrap', 300, 5, 68, 1, 'manual_estimate', 'medium', 'Soft rice-based swallow.'),
('efo riro', array['vegetable soup', 'spinach soup'], 'Nigeria', '1 bowl', 250, 15, 10, 18, 'manual_estimate', 'medium', 'High fiber; calories depend on palm oil and protein.'),
('ogbono soup', array['draw soup'], 'Nigeria', '1 bowl', 300, 12, 8, 22, 'manual_estimate', 'medium', 'Rich soup; calories depend on oil and protein additions.'),
('okra soup', array['ila'], 'Nigeria', '1 bowl', 180, 10, 8, 12, 'manual_estimate', 'medium', 'Calories depend on oil and protein additions.'),
('afang soup', array['okazi soup'], 'Nigeria', '1 bowl', 350, 20, 10, 25, 'manual_estimate', 'medium', 'Nutrient-dense soup with leafy greens.'),
('oha soup', array['ora soup'], 'Nigeria', '1 bowl', 320, 18, 10, 20, 'manual_estimate', 'medium', 'Calories vary by oil and meat/fish content.'),
('pepper soup', array['peppersoup', 'goat meat peppersoup', 'fish peppersoup'], 'Nigeria', '1 bowl', 150, 20, 5, 5, 'manual_estimate', 'medium', 'Light soup; calories depend on protein type and portion.'),
('tomato stew', array['red stew'], 'Nigeria', '1 serving', 200, 5, 10, 15, 'manual_estimate', 'medium', 'Oil quantity can change calories heavily.'),
('puff puff', array['fried dough', 'bofrot'], 'Nigeria', '1 piece', 150, 2, 20, 7, 'manual_estimate', 'medium', 'Deep-fried dough; size and oil absorption vary.'),
('plantain chips', array['dodo chips', 'ipele'], 'Nigeria', '1 small bag', 280, 2, 35, 15, 'manual_estimate', 'medium', 'Fried snack; calories vary by bag size.'),
('fried plantain', array['dodo'], 'Nigeria', '1 cup sliced', 250, 2, 40, 10, 'manual_estimate', 'medium', 'Absorbs oil during frying.'),
('roasted plantain', array['boli'], 'Nigeria', '1 medium plantain', 200, 2, 50, 0, 'manual_estimate', 'medium', 'Healthier alternative to fried plantain.'),
('meat pie', array['nigerian meat pie'], 'Nigeria', '1 piece', 450, 12, 40, 25, 'manual_estimate', 'medium', 'High calorie due to pastry and fat.'),
('scotch egg', array['egg roll'], 'Nigeria', '1 piece', 380, 15, 20, 28, 'manual_estimate', 'medium', 'Breaded and deep-fried.'),
('chin chin', array['fried dough bits'], 'Nigeria', '1 cup', 400, 5, 50, 20, 'manual_estimate', 'medium', 'High calorie snack; serving size varies.'),
('ponmo', array['cow skin'], 'Nigeria', '1 piece', 40, 8, 0, 1, 'manual_estimate', 'medium', 'Low calorie connective tissue; piece size varies.'),
('shaki', array['tripe'], 'Nigeria', '1 piece', 80, 15, 0, 2, 'manual_estimate', 'medium', 'Common soup protein; piece size varies.'),
('stockfish', array['okporoko'], 'Nigeria', '1 piece', 100, 22, 0, 1, 'manual_estimate', 'medium', 'Dried, protein-dense fish.'),
('smoked fish', array['dry fish'], 'Nigeria', '1 piece', 90, 18, 0, 2, 'manual_estimate', 'medium', 'Adds flavor and protein to soups.'),
('ewa agoyin', array['beans and sauce'], 'Nigeria', '1 plate', 450, 20, 55, 18, 'manual_estimate', 'medium', 'Beans served with spicy, oil-rich stew.'),
('pap', array['ogi', 'akamu'], 'Nigeria', '1 bowl', 150, 2, 35, 1, 'manual_estimate', 'medium', 'Fermented corn pudding, usually eaten with akara.'),
('okpa', array['bambara nut pudding'], 'Nigeria', '1 wrap', 300, 15, 40, 8, 'manual_estimate', 'medium', 'Nutty flavor, high protein content.'),
('asun', array['spicy goat meat'], 'Nigeria', '1 serving', 280, 25, 2, 20, 'manual_estimate', 'medium', 'Roasted goat meat with peppers.'),
('gizdodo', array['gizzard and plantain'], 'Nigeria', '1 cup', 380, 18, 45, 15, 'manual_estimate', 'medium', 'Fried plantains mixed with spicy gizzard.'),
('abacha', array['african salad'], 'Nigeria', '1 bowl', 280, 6, 40, 12, 'manual_estimate', 'medium', 'Shredded cassava with palm oil and spices.'),
('noodles', array['indomie'], 'Nigeria', '1 pack', 350, 7, 50, 14, 'manual_estimate', 'medium', 'Quick meal, often prepared with veggies/egg.'),
('sausage roll', array['gala'], 'Nigeria', '1 piece', 320, 6, 35, 16, 'manual_estimate', 'medium', 'Common snack, processed pastry.'),
('bitterleaf soup', array['ofe onugbu'], 'Nigeria', '1 bowl', 250, 15, 12, 18, 'manual_estimate', 'medium', 'Contains bitterleaf, meat, and palm oil.'),
('gbegiri', array['beans soup'], 'Nigeria', '1 bowl', 150, 8, 20, 5, 'manual_estimate', 'medium', 'Mashed brown beans soup, often with ewedu.'),
('ewedu', array['jute leaves soup'], 'Nigeria', '1 bowl', 80, 4, 10, 2, 'manual_estimate', 'medium', 'Light leafy soup; calories vary by additions.'),
('banga soup', array['palm nut soup'], 'Nigeria', '1 bowl', 380, 12, 15, 30, 'manual_estimate', 'medium', 'High fat content from palm fruit extract.'),
('ofe nsala', array['white soup'], 'Nigeria', '1 bowl', 220, 25, 10, 8, 'manual_estimate', 'medium', 'Light soup; calories vary by fish/meat and thickener.'),
('garden egg stew', array['eggplant stew'], 'Nigeria', '1 serving', 180, 5, 15, 12, 'manual_estimate', 'medium', 'Vegetable-rich stew; oil quantity changes calories.'),
('ofada rice', array['local rice'], 'Nigeria', '1 cup', 320, 7, 65, 2, 'manual_estimate', 'medium', 'Unpolished local rice, high fiber.'),
('fried yam', array['dundu'], 'Nigeria', '1 cup', 300, 3, 50, 10, 'manual_estimate', 'medium', 'Deep-fried yam slices.'),
('fried sweet potato', array['fried potatoes'], 'Nigeria', '1 cup', 280, 2, 45, 10, 'manual_estimate', 'medium', 'Street food favorite.'),
('roasted corn', array['agbado'], 'Nigeria', '1 cob', 150, 5, 30, 2, 'manual_estimate', 'medium', 'Usually eaten with coconut or pear.'),
('cow leg', array['bokoto'], 'Nigeria', '1 piece', 150, 18, 0, 9, 'manual_estimate', 'medium', 'Rich in collagen and fats; piece size varies.'),
('snail', array['igbin'], 'Nigeria', '1 medium piece', 60, 12, 1, 1, 'manual_estimate', 'medium', 'Lean, high protein source.'),
('fried fish', array['panla', 'croaker'], 'Nigeria', '1 piece', 200, 20, 0, 12, 'manual_estimate', 'medium', 'Deep-fried, oil adds calories.'),
('yam porridge', array['asaro', 'potash yam'], 'Nigeria', '1 bowl', 380, 5, 65, 12, 'manual_estimate', 'medium', 'Cooked with palm oil, crayfish, and veggies.'),
('plantain porridge', array['porridge plantain'], 'Nigeria', '1 bowl', 350, 4, 60, 10, 'manual_estimate', 'medium', 'Often made with unripe or semi-ripe plantain.'),
('spaghetti jollof', array['jollof pasta'], 'Nigeria', '1 cup', 320, 9, 55, 7, 'manual_estimate', 'medium', 'Pasta cooked in tomato and pepper stew.'),
('concoction rice', array['native rice'], 'Nigeria', '1 cup', 340, 6, 60, 9, 'manual_estimate', 'medium', 'Rice cooked with palm oil, locust beans, and dried fish.'),
('akara and bread', array['bean cake sandwich'], 'Nigeria', '1 serving', 500, 15, 65, 20, 'manual_estimate', 'medium', 'Street combo: akara stuffed inside agege bread.'),
('fried egg and bread', array['egg sandwich'], 'Nigeria', '1 serving', 380, 14, 40, 18, 'manual_estimate', 'medium', 'Common breakfast, often with fried plantain.'),
('custard', array['pap substitute'], 'Nigeria', '1 bowl', 200, 2, 45, 1, 'manual_estimate', 'medium', 'Usually eaten with evaporated milk and sugar.'),
('noodles with egg', array['egg noodles'], 'Nigeria', '1 pack + 1 egg', 450, 14, 55, 20, 'manual_estimate', 'medium', 'Indomie with fried or boiled egg.'),
('puff puff with pepper', array['spicy puff puff'], 'Nigeria', '3 pieces', 300, 3, 40, 14, 'manual_estimate', 'medium', 'Deep-fried dough balls with scotch bonnet.'),
('kuli kuli', array['peanut snack'], 'Nigeria', '1 small pack', 350, 25, 10, 25, 'manual_estimate', 'medium', 'Hard, crunchy peanut-based snack.'),
('kilishi', array['dried spicy beef'], 'Nigeria', '1 serving', 200, 35, 2, 5, 'manual_estimate', 'medium', 'Spiced, sun-dried, and grilled beef jerky.'),
('roasted groundnut', array['peanuts'], 'Nigeria', '1 cup', 450, 20, 15, 35, 'manual_estimate', 'medium', 'Commonly sold in traffic, often with sugar-coated variants.'),
('boli and groundnut', array['roasted plantain and peanuts'], 'Nigeria', '1 serving', 350, 8, 55, 12, 'manual_estimate', 'medium', 'Classic pairing of roasted plantain and nuts.'),
('edikang ikong', array['vegetable soup'], 'Nigeria', '1 bowl', 300, 25, 8, 20, 'manual_estimate', 'medium', 'Very protein-dense with pumpkin and waterleaf.'),
('stewed beans', array['brown beans'], 'Nigeria', '1 plate', 320, 18, 48, 8, 'manual_estimate', 'medium', 'Plain boiled beans with a side of pepper stew.'),
('peppered gizzard', array['dodo gizzard'], 'Nigeria', '1 serving', 400, 25, 30, 20, 'manual_estimate', 'medium', 'Spicy stir-fried gizzard, usually party food.'),
('fried meat', array['shaki/beef fry'], 'Nigeria', '1 piece', 120, 12, 0, 8, 'manual_estimate', 'medium', 'Deep-fried pre-boiled meat.'),
('tuwo masara', array['corn swallow'], 'Nigeria', '1 medium wrap', 320, 6, 70, 2, 'manual_estimate', 'medium', 'Corn-based swallow, popular in the North.'),
('miyan kuka', array['baobab leaf soup'], 'Nigeria', '1 bowl', 180, 8, 10, 12, 'manual_estimate', 'medium', 'Northern soup made with dried baobab leaves.'),
('fura da nono', array['millet and milk'], 'Nigeria', '1 bottle/cup', 350, 10, 50, 12, 'manual_estimate', 'medium', 'Spiced millet dough balls in fermented milk.'),
('tuwo shinkafa miyan kuka', array['rice swallow and soup'], 'Nigeria', '1 plate', 450, 12, 80, 14, 'manual_estimate', 'medium', 'Classic Northern meal combination.'),
('ofe owerri', array['oha and uziza soup'], 'Nigeria', '1 bowl', 380, 22, 10, 28, 'manual_estimate', 'medium', 'Rich soup using multiple types of greens.'),
('ukwa', array['african breadfruit'], 'Nigeria', '1 bowl', 350, 10, 60, 8, 'manual_estimate', 'medium', 'Boiled breadfruit porridge, very nutritious.'),
('fried yam and egg', array['dundu and egg'], 'Nigeria', '1 serving', 450, 15, 60, 20, 'manual_estimate', 'medium', 'Popular breakfast or lunch option.'),
('bread and tea', array['agege bread'], 'Nigeria', '2 slices + tea', 350, 8, 55, 10, 'manual_estimate', 'medium', 'Standard Nigerian quick breakfast.'),
('fish pie', array['fish pastry'], 'Nigeria', '1 medium pie', 400, 12, 42, 22, 'manual_estimate', 'medium', 'Pastry filled with spiced fish flakes.'),
('fried snail', array['peppered snail'], 'Nigeria', '1 serving', 120, 20, 2, 4, 'manual_estimate', 'medium', 'Spicy fried snails, a high-end appetizer.'),
('dodo ikire', array['overripe plantain snack'], 'Nigeria', '1 pack', 350, 3, 55, 14, 'manual_estimate', 'medium', 'Sweet, chewy snack from overripe plantains.'),
('moin moin elemi meje', array['rich moi moi'], 'Nigeria', '1 wrap', 350, 18, 28, 18, 'manual_estimate', 'medium', 'Moi moi fortified with egg, liver, and fish.'),
('roasted yam', array['iyoolo'], 'Nigeria', '1 slice', 200, 3, 48, 0, 'manual_estimate', 'medium', 'Roasted over charcoal, often with palm oil sauce.'),
('cow tail', array['edo'], 'Nigeria', '1 piece', 250, 20, 0, 18, 'manual_estimate', 'medium', 'Often used in pepper soup, very fatty/tender.'),
('smoked chicken', array['dried chicken'], 'Nigeria', '1 piece', 160, 25, 0, 6, 'manual_estimate', 'medium', 'Often used in native soups like Edikang Ikong.')

on conflict (normalized_food_name, country_context) do update set
  aliases = excluded.aliases,
  default_portion = excluded.default_portion,
  calories_estimate = excluded.calories_estimate,
  protein_g = excluded.protein_g,
  carbs_g = excluded.carbs_g,
  fat_g = excluded.fat_g,
  source = excluded.source,
  confidence = excluded.confidence,
  notes = excluded.notes,
  updated_at = now();
