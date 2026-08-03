# AI Career Intelligence Platform - Analysis Report

## 1. Overview
The platform is a Flask-based web application that helps students evaluate placement readiness by combining uploaded resumes, score inputs, and a simple rule-based skill-gap analysis. The implementation uses SQLite for persistence and a lightweight dashboard experience for results.

## 2. Functional Scope Implemented
- Student registration and login
- Resume upload flow (PDF accepted in the UI)
- Resume text extraction and skill identification
- Readiness scoring based on scores, project count, and extracted skills
- Skill-gap detection and recommendations
- Dashboard view for latest analysis results

## 3. Database Design
The SQLite schema contains three tables:
- students: stores profile and authentication data
- resumes: stores uploaded resume metadata and extracted skills
- analysis_results: stores readiness score, label, missing skills, and recommendations

## 4. Architecture Summary
- Frontend: Flask templates with HTML/CSS
- Backend: Flask routes and Python business logic
- Data layer: SQLite
- File storage: local uploads folder inside the app instance directory

## 5. Future Improvements
- Add real PDF parsing library support for richer resume extraction
- Introduce a trained ML model for more accurate readiness prediction
- Add user sessions, password hashing, and stronger security controls
- Expand dashboard visuals using charts
- Add admin management for job roles and recommendations
