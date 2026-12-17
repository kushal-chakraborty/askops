-- Application state (doc section 10). Stage 1 has no pgvector, so the embedding
-- columns are left out; a stage 2 migration adds the extension and the columns.

CREATE TABLE askops.app_user (
  id uuid PRIMARY KEY,
  invite_code_hash text NOT NULL UNIQUE,
  role text NOT NULL CHECK (role IN ('viewer', 'analyst', 'admin')),
  daily_cost_cap_usd numeric(6, 2) NOT NULL DEFAULT 0.50,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE askops.user_organization (
  user_id uuid NOT NULL REFERENCES askops.app_user(id),
  organization_id uuid NOT NULL REFERENCES ops_data.organization(id),
  PRIMARY KEY (user_id, organization_id)
);

CREATE TABLE askops.schema_card (
  id serial PRIMARY KEY,
  object_name text NOT NULL,
  column_name text,
  description text NOT NULL,
  tsv tsvector
);

CREATE TABLE askops.glossary (
  term text PRIMARY KEY,
  definition text NOT NULL,
  sql_hint text
);

CREATE TABLE askops.solved_example (
  id serial PRIMARY KEY,
  question text NOT NULL,
  sql text NOT NULL,
  verified boolean NOT NULL DEFAULT false
);

CREATE TABLE askops.runbook_chunk (
  id serial PRIMARY KEY,
  doc text NOT NULL,
  heading text,
  body text NOT NULL,
  tsv tsvector
);

CREATE TABLE askops.question (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES askops.app_user(id),
  conversation_id uuid NOT NULL,
  text text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE askops.trace (
  id uuid PRIMARY KEY,
  question_id uuid NOT NULL REFERENCES askops.question(id),
  outcome text NOT NULL CHECK (outcome IN ('answered', 'clarified', 'refused', 'error', 'budget_stop')),
  model text NOT NULL,
  prompt_version text NOT NULL,
  total_ms int,
  cost_usd numeric(8, 5),
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE askops.span (
  id uuid PRIMARY KEY,
  trace_id uuid NOT NULL REFERENCES askops.trace(id),
  parent_id uuid REFERENCES askops.span(id),
  name text NOT NULL,                      -- retrieve | generate | guard | execute | compose | repair
  started_at timestamptz NOT NULL,
  duration_ms int NOT NULL,
  tokens_in int,
  tokens_out int,
  tokens_cached int,
  cost_usd numeric(8, 5),
  attributes jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE askops.eval_case (
  id text PRIMARY KEY,
  set_name text NOT NULL,                  -- golden_dev | golden_heldout | attack | bird_slice | mini
  band text,
  question text NOT NULL,
  gold_sql text,
  expected_behavior text NOT NULL CHECK (expected_behavior IN ('answer', 'clarify', 'refuse')),
  tags text[] NOT NULL DEFAULT '{}'
);

CREATE TABLE askops.eval_run (
  id uuid PRIMARY KEY,
  git_sha text NOT NULL,
  model text NOT NULL,
  prompt_version text NOT NULL,
  config jsonb NOT NULL,
  mode text NOT NULL CHECK (mode IN ('live', 'replay')),
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE askops.eval_result (
  run_id uuid NOT NULL REFERENCES askops.eval_run(id),
  case_id text NOT NULL REFERENCES askops.eval_case(id),
  passed boolean NOT NULL,
  exec_match boolean,
  sql_valid boolean,
  behavior_ok boolean,
  faithful boolean,
  latency_ms int,
  cost_usd numeric(8, 5),
  failure_class text,
  PRIMARY KEY (run_id, case_id)
);

CREATE TABLE askops.feedback (
  id uuid PRIMARY KEY,
  trace_id uuid NOT NULL REFERENCES askops.trace(id),
  user_id uuid NOT NULL REFERENCES askops.app_user(id),
  rating smallint NOT NULL CHECK (rating IN (-1, 1)),
  comment text,
  promote_to_case boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE askops.usage_day (
  user_id uuid NOT NULL REFERENCES askops.app_user(id),
  day date NOT NULL,
  cost_usd numeric(8, 5) NOT NULL DEFAULT 0,
  questions int NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, day)
);

CREATE INDEX ON askops.trace (question_id);
CREATE INDEX ON askops.span (trace_id);
