import os
import sqlite3
from datetime import datetime, timezone
from .roles_data import ROLES_DATA

def get_db(db_path):
    """Obtain a SQLite database connection with row factory enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    # Enable foreign keys support in SQLite
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path):
    """
    Creates the 11 normalized tables and seeds the career database.
    """
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = get_db(db_path)
    
    # 1. Create Tables
    conn.executescript(
        """
        -- Users Table
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            target_role TEXT NOT NULL,
            is_verified INTEGER DEFAULT 0,
            failed_login_attempts INTEGER DEFAULT 0,
            locked_until TEXT,
            created_at TEXT NOT NULL
        );

        -- User Profiles Table (Normalized)
        CREATE TABLE IF NOT EXISTS user_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            interests TEXT,
            education TEXT,
            personality TEXT,
            aptitude TEXT,
            preferred_industry TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        -- OTP Codes Table (Email verification & 2FA codes)
        CREATE TABLE IF NOT EXISTS otp_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            code TEXT NOT NULL,
            otp_type TEXT NOT NULL, -- 'verification' or '2fa'
            expires_at TEXT NOT NULL,
            attempts INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );

        -- Roles Table (Comprehensive career roles database)
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            title TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL,
            eligibility TEXT NOT NULL,
            roadmap TEXT NOT NULL,
            salary_range TEXT NOT NULL,
            top_companies TEXT NOT NULL,
            future_scope TEXT NOT NULL,
            learning_resources TEXT NOT NULL
        );

        -- Skills Master Table
        CREATE TABLE IF NOT EXISTS skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        -- Role-Skills Mapping Table (Junction)
        CREATE TABLE IF NOT EXISTS role_skills (
            role_id INTEGER,
            skill_id INTEGER,
            PRIMARY KEY (role_id, skill_id),
            FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
            FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE
        );

        -- Resumes Table
        CREATE TABLE IF NOT EXISTS resumes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            file_name TEXT NOT NULL,
            extracted_skills TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        -- Analysis Results Table (Placement Readiness Runs)
        CREATE TABLE IF NOT EXISTS analysis_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            readiness_score REAL NOT NULL,
            readiness_label TEXT NOT NULL,
            coding_score REAL NOT NULL,
            aptitude_score REAL NOT NULL,
            communication_score REAL NOT NULL,
            project_count INTEGER NOT NULL,
            target_role TEXT NOT NULL,
            missing_skills TEXT NOT NULL,
            recommendations TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        -- Recommendations Table (Top 5 AI Career recommendations)
        CREATE TABLE IF NOT EXISTS recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            recommended_roles TEXT NOT NULL, -- Stores JSON string
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        -- Login Logs Table
        CREATE TABLE IF NOT EXISTS login_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip_address TEXT NOT NULL,
            email TEXT,
            status TEXT NOT NULL, -- 'success', 'failed_credentials', 'failed_2fa', 'locked_out'
            timestamp TEXT NOT NULL
        );

        -- Audit Logs Table
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            details TEXT,
            ip_address TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        );
        """
    )
    
    # 2. Seed Roles and Skills
    # Check if roles are already seeded
    count = conn.execute("SELECT COUNT(*) FROM roles").fetchone()[0]
    if count == 0:
        print("Seeding Career Roles and Skills database...")
        for r in ROLES_DATA:
            try:
                # Insert role
                conn.execute(
                    """
                    INSERT OR IGNORE INTO roles (category, title, description, eligibility, roadmap, salary_range, top_companies, future_scope, learning_resources)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (r["category"], r["title"], r["description"], r["eligibility"], r["roadmap"], r["salary_range"], r["top_companies"], r["future_scope"], r["learning_resources"])
                )
                role_row = conn.execute("SELECT id FROM roles WHERE title = ?", (r["title"],)).fetchone()
                if role_row:
                    role_id = role_row["id"]
                    
                    # Parse and seed skills
                    skills_list = [s.strip() for s in r["skills"].split(",") if s.strip()]
                    for s_name in skills_list:
                        # Insert skill (or ignore if exists)
                        conn.execute("INSERT OR IGNORE INTO skills (name) VALUES (?)", (s_name,))
                        skill_row = conn.execute("SELECT id FROM skills WHERE name = ?", (s_name,)).fetchone()
                        if skill_row:
                            skill_id = skill_row["id"]
                            # Map to role
                            conn.execute("INSERT OR IGNORE INTO role_skills (role_id, skill_id) VALUES (?, ?)", (role_id, skill_id))
            except Exception as e:
                print(f"Failed to seed role '{r['title']}': {e}")
                
        conn.commit()
        print("Seeding complete.")
        
    conn.close()
