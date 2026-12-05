# Admin-Provisioned 3rd-Year Bachelor Student Authentication (Supabase SQL + pgcrypto)

Replace self-service student registration and magic links with an administrator-provisioned **Sign-In Only** authentication architecture backed by a custom Supabase PostgreSQL `students` table using `pgcrypto` bcrypt password hashing and strict **3rd-Year Bachelor** enrollment verification.

## User Review & Critical Decisions

> [!IMPORTANT]
> Confirmed design choices from your clarifications are locked in below. Review the SQL security architecture and session strategy before proceeding.

- **Confirmed Decision 1 (Credential Storage & Verification)**: Use a custom Supabase PostgreSQL `students` table with `pgcrypto` bcrypt password hashing (`crypt` + `gen_salt('bf')`) rather than self-registered Supabase Auth accounts.
- **Confirmed Decision 2 (Enrollment Eligibility Rule)**: Enforce strict **3rd-year Bachelor** access (`program_level = 'bachelor'` and `academic_year = 3`), explicitly blocking 1st-year, 2nd-year, Master, and inactive accounts.
- **Confirmed Decision 3 (Provisioning & Login UI)**: Convert the login screen to **Sign-In Only** (remove Register and Magic Link tabs) and provide ready-to-run SQL scripts for table creation, administrator student insertion, and verification queries.
- **Security Design Decision (Server-Mediated Verification + RLS Isolation)**: Keep Row-Level Security (RLS) enabled on the `students` table with **zero public read policies** so browser clients can never query emails or password hashes directly. The Express backend invokes a `SECURITY DEFINER` PostgreSQL RPC function (`verify_third_year_student_login`) to verify email, password, active status, program, and year atomically, then issues a signed session token verified on protected `/api/*` requests.

## 1. Overview & Core Concept

- **What It Does**: Allows university administrators to pre-create student accounts and passwords directly in Supabase PostgreSQL. Students sign in through PORMA's Sign-In screen using their assigned university email and password; the backend verifies both credential validity and 3rd-year Bachelor enrollment status against the database before unlocking the AI tutoring workspace.
- **Target Audience / Persona**:
  - **University Administrators**: Provision and update student cohorts, academic year/program assignments, and passwords via SQL scripts in the Supabase SQL Editor.
  - **3rd-Year Bachelor of Excellence Students**: Sign in with pre-assigned university credentials without needing self-registration.
- **Key Value**: Enforces strict institutional cohort gating (3rd-year Bachelor only), eliminates unauthorized self-signups, and keeps password hashes protected inside PostgreSQL.

## 2. User Experience & Visual Design

- **Key User Flows**:
  1. **Unauthenticated Entry**: Student opens PORMA and sees a focused, dark obsidian **Sign in to PORMA** screen containing only the **University Email** field, **Password** field (with visibility toggle), clear validation/error banners, and the primary **Sign in** action. Self-registration and magic-link tabs are completely removed.
  2. **Database Verification & Rejection Feedback**:
     - If the email does not exist or password does not match -> displays `"Invalid university email or password."`
     - If the student exists and credentials match, but `program_level` is `'master'` or `academic_year` is not `3` (e.g., 1st year) -> displays a clear eligibility message such as `"Access is restricted to active 3rd-year Bachelor students."`
     - If the account is deactivated (`is_active = false`) -> displays `"This student account is currently inactive. Contact your university administrator."`
  3. **Authenticated Session**: On valid 3rd-year Bachelor verification, PORMA opens the full tutoring workspace, displays the student's university email, full name, and cohort (`Bachelor · Year 3`) in the sidebar account panel, scopes chat history per student ID, and provides **Sign out**.
- **Visual Identity & Theme**:
  - *Aesthetic Direction*: Minimal, restrained academic dark-mode interface preserving PORMA's dot-matrix obsidian canvas (`#0B0C0F` background field, `#14151A` surface card, `#2589FF` primary focal CTA).
  - *Color Budget (60-30-10)*: 60% obsidian dot-matrix backdrop, 30% slate/charcoal elevated card and hairline borders (`white/10`), 10% azure primary submit CTA and semantic error/eligibility alerts paired with explicit icons and labels (never color alone).
  - *Typography & Layout*: Balanced single-column centered sign-in card (`max-w-[420px]`), `tabular-nums` for year/cohort metadata, generous 24px card padding, and single-line controls (`whitespace-nowrap`).
- **Interactive Feedback & Motion**:
  - Immediate loading spinner on **Sign in** submission, inline academic email format feedback, smooth 150ms border focus transitions, and clear recovery without page reload on failed login attempts.

## 3. Key Product Decisions & Trade-Offs

- **Decision 1: Server-Side RPC Verification + Signed Session Token vs. Direct Client Table Query**
  - *Chosen Approach*: Expose an Express `POST /api/auth/login` endpoint that calls a `SECURITY DEFINER` Supabase RPC (`verify_third_year_student_login`) and signs an `HMAC-SHA256` session token verified by `GET /api/auth/session` and `POST /api/chat`.
  - *Why*: Never exposes password hashes or student roster rows to browser network traffic, works reliably inside sandboxed iframes where third-party cookies are blocked, and avoids requiring `SUPABASE_SERVICE_ROLE_KEY` if the RPC executes safely under `SECURITY DEFINER` with RLS blocking direct table access.
  - *Alternatives Considered*: Direct client-side `SELECT` on `students` (insecure—leaks password hashes and student list) or passwordless Supabase Auth (ruled out because admins must assign passwords directly in SQL).

- **Decision 2: Database-Level Check Constraints & Dedicated Program/Year Columns**
  - *Chosen Approach*: Store `program_level` (`'bachelor' | 'master' | 'doctorate'`) and `academic_year` (`SMALLINT` 1–5) as explicit typed columns with `CHECK` constraints, plus `is_active` (`BOOLEAN`).
  - *Why*: Makes administrator queries unambiguous, prevents invalid year/program values, and guarantees accurate rejection of 1st-year or Master students at login time.
  - *Alternatives Considered*: Parsing year/program from email strings (brittle across universities).

- **Decision 3: `pgcrypto` Blowfish/Bcrypt Password Hashing**
  - *Chosen Approach*: Enable PostgreSQL's `pgcrypto` extension and hash every admin-inserted password with `crypt('<plain_password>', gen_salt('bf', 10))`.
  - *Why*: Industry-standard salted adaptive hashing built natively into Supabase PostgreSQL, with zero plaintext credential storage.

## 4. Technical Architecture & Data Strategy *(Technical Reference)*

### Architecture & Component Diagram

```text
┌───────────────────────────┐         POST /api/auth/login         ┌─────────────────────────────┐
│  React Client (Browser)   │ ───────────────────────────────────► │  Express Server (/api/*)    │
│                           │   { email, password }                │                             │
│  ┌─────────────────────┐  │                                      │  1. Normalize email         │
│  │ Sign-In Only Screen │  │ ◄─────────────────────────────────── │  2. Call Supabase RPC       │
│  └─────────┬───────────┘  │   { token, studentProfile } | 401/403│  3. Sign HMAC session token │
│            │              │                                      └──────────────┬──────────────┘
│            ▼              │                                                     │
│  ┌─────────────────────┐  │         POST /api/chat (Bearer)                     │ rpc('verify_third_year_student_login')
│  │ AuthContext Session │  │ ───────────────────────────────────►                ▼
│  └─────────┬───────────┘  │                                      ┌─────────────────────────────┐
│            │              │                                      │ Supabase PostgreSQL         │
│            ▼              │                                      │                             │
│  ┌─────────────────────┐  │                                      │  ┌───────────────────────┐  │
│  │ PORMA Tutor App     │  │                                      │  │ students table (RLS)  │  │
│  │ + Sidebar Account   │  │                                      │  │ - id, email, full_name│  │
│  └─────────────────────┘  │                                      │  │ - password_hash (bf)  │  │
└───────────────────────────┘                                      │  │ - program_level       │  │
                                                                   │  │ - academic_year       │  │
                                                                   │  │ - is_active           │  │
                                                                   │  └───────────────────────┘  │
                                                                   └─────────────────────────────┘
```

### Data Model & SQL Schema (Supabase PostgreSQL)

1. **Enable Extension & Create `students` Table**:
   - Enables `pgcrypto` for bcrypt hashing (`gen_salt('bf', 10)` and `crypt`).
   - Creates `public.students` with:
     - `id` (`uuid`, primary key, default `gen_random_uuid()`)
     - `email` (`text`, unique, normalized lowercase constraint)
     - `full_name` (`text`, not null)
     - `password_hash` (`text`, not null — bcrypt hash via `pgcrypto`)
     - `program_level` (`text`, not null, `CHECK (program_level IN ('bachelor', 'master', 'doctorate'))`)
     - `academic_year` (`smallint`, not null, `CHECK (academic_year BETWEEN 1 AND 5)`)
     - `is_active` (`boolean`, not null, default `true`)
     - `created_at` / `updated_at` (`timestamptz`)
   - Enables Row-Level Security (`ALTER TABLE public.students ENABLE ROW LEVEL SECURITY;`) with **no public policies**, blocking direct client reads/writes.

2. **Administrator Provisioning Queries**:
   - Single-student and batch `INSERT` queries hashing admin-assigned passwords on write using `crypt('AdminTempPass123!', gen_salt('bf', 10))`.
   - Password reset query (`UPDATE public.students SET password_hash = crypt(..., gen_salt('bf', 10)) WHERE email = ...`) and cohort promotion/deactivation queries.

3. **Verification Query & `SECURITY DEFINER` RPC (`verify_third_year_student_login`)**:
   - Accepts `(p_email text, p_password text)`.
   - Looks up the student by `lower(trim(p_email))`.
   - Verifies password with `student.password_hash = crypt(p_password, student.password_hash)`.
   - Verifies `student.is_active = true`.
   - Verifies `student.program_level = 'bachelor'` **AND** `student.academic_year = 3` (returning distinct status codes such as `'invalid_credentials'`, `'inactive_account'`, `'ineligible_program_or_year'`, or `'ok'` with student metadata — never returning `password_hash`).

### Interactive Component & State Mapping

- **Auth State Context**: Restores signed student session token on mount via `GET /api/auth/session`, handles `signIn(email, password)` against `POST /api/auth/login`, attaches `Authorization: Bearer <token>` to `/api/chat`, and clears session on `signOut()`.
- **Sign-In Form**: Single-mode form (no Register or Magic Link tabs), tracks `email`, `password`, `showPassword`, `submitting`, and typed backend error/eligibility messages.
- **Protected Tutor Pipeline (`/api/chat`)**: Verifies the signed session token (confirming `program_level === 'bachelor'` and `academic_year === 3`) before invoking Gemini RAG retrieval and streaming.
- **Setup Migration Asset**: Provide a clean, copy-ready SQL file containing the full table definition, `pgcrypto` setup, RLS policies, RPC verification function, direct verification `SELECT` query, and example administrator `INSERT` statements (including 3rd-year Bachelor examples and negative test rows such as 1st-year Bachelor / Master students).
