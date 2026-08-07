import os
import json
import sqlite3
import requests
from .database import get_db

def get_career_recommendations(db_path, profile, use_openrouter=True):
    """
    Computes top 5 career recommendations based on user profile parameters:
    skills, interests, education, personality, aptitude, preferred_industry.
    
    Returns a list of 5 dictionaries:
    [
       {
          "title": "Role Title",
          "category": "Category",
          "match_score": 85,
          "skills_gap": ["Skill A", "Skill B"],
          "recommended_courses": ["Course X: URL"],
          "roadmap": "Step 1 -> Step 2"
       },
       ...
    ]
    """
    # 1. Fetch all roles from database
    conn = get_db(db_path)
    roles_rows = conn.execute("SELECT id, title, category, description, roadmap, learning_resources FROM roles").fetchall()
    roles_list = []
    for r in roles_rows:
        # Get skills for this role
        skills_rows = conn.execute(
            """
            SELECT s.name FROM skills s
            JOIN role_skills rs ON rs.skill_id = s.id
            WHERE rs.role_id = ?
            """,
            (r["id"],)
        ).fetchall()
        role_skills = [s["name"] for s in skills_rows]
        roles_list.append({
            "title": r["title"],
            "category": r["category"],
            "description": r["description"],
            "skills": role_skills,
            "roadmap": r["roadmap"],
            "learning_resources": r["learning_resources"]
        })
    conn.close()

    if not roles_list:
        return []

    # 2. Try OpenRouter LLM Recommendations
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if use_openrouter and api_key:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5000",
            "X-Title": "AI Career Intelligence Platform"
        }
        
        # Prepare roles metadata summary for the prompt
        roles_summary = []
        for r in roles_list:
            roles_summary.append(f"- {r['title']} (Category: {r['category']}, Required Skills: {', '.join(r['skills'])})")
        roles_string = "\n".join(roles_summary)
        
        prompt = f"""
You are an expert AI Career Guidance Counselor. 
Analyze the candidate's profile and recommend the Top 5 career paths out of the allowed list of roles.

Candidate Profile:
- Current Skills: {profile.get('skills', '')}
- Personal Interests: {profile.get('interests', '')}
- Education Background: {profile.get('education', '')}
- Personality Type/Traits: {profile.get('personality', '')}
- Aptitude Performance: {profile.get('aptitude', '')}
- Preferred Industry sector: {profile.get('preferred_industry', '')}

Allowed List of Roles (You must pick EXACTLY 5 from this list, do not invent new titles):
{roles_string}

For EACH of the top 5 recommended roles, provide:
1. The exact role title from the list.
2. A match score (0 to 100) based on profile alignment.
3. The skills gap (which required skills from the role are missing from the candidate's current skills).
4. List of 2 specific recommended online courses or tutorial links. IMPORTANT: Do not invent or hallucinate specific course-level URL paths (e.g., /learn/nonexistent-course-slug) on Coursera or edX as they cause 404 errors. Instead, construct search-query URLs which are 100% guaranteed to work, such as: 'https://www.coursera.org/search?query=[SkillName]' or 'https://www.edx.org/search?q=[SkillName]'.
5. A brief step-by-step career roadmap to land this role.

You must respond ONLY with a valid JSON array of objects. Do not include markdown code blocks or any conversational text. The JSON response must match this schema:
[
  {{
    "title": "Exact Role Title",
    "match_score": 90,
    "skills_gap": ["Missing Skill 1", "Missing Skill 2"],
    "recommended_courses": ["Learn [Skill] on [Platform]: [URL]", ...],
    "roadmap": "Step 1 -> Step 2 -> Step 3"
  }},
  ...
]
"""
        payload = {
            "model": "google/gemini-2.5-flash",
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 1500
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            if response.status_code == 200:
                result = response.json()
                content = result["choices"][0]["message"]["content"].strip()
                if content.startswith("```json"):
                    content = content[7:]
                if content.endswith("```"):
                    content = content[:-3]
                content = content.strip()
                recommendations = json.loads(content)
                # Ensure it returns exactly 5
                if isinstance(recommendations, list) and len(recommendations) > 0:
                    # Inject categories from our database
                    role_cats = {r["title"]: r["category"] for r in roles_list}
                    for rec in recommendations:
                        rec["category"] = role_cats.get(rec.get("title"), "General")
                    return recommendations[:5]
            else:
                print(f"OpenRouter Recommend API error: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"Failed to fetch recommendations from OpenRouter: {e}")

    # 3. Local Fallback Vector Math (Keyword Overlap)
    print("Falling back to local keyword overlap recommendation engine...")
    user_skills = set(s.strip().lower() for s in profile.get("skills", "").split(",") if s.strip())
    user_interests = set(w.strip().lower() for w in profile.get("interests", "").replace(",", " ").split() if len(w.strip()) > 2)
    user_industry = profile.get("preferred_industry", "").strip().lower()
    
    scored_roles = []
    for r in roles_list:
        role_title_lower = r["title"].lower()
        role_skills_lower = [s.lower() for s in r["skills"]]
        
        # Calculate skill overlap
        matched_skills = user_skills & set(role_skills_lower)
        skill_score = (len(matched_skills) / len(role_skills_lower)) * 50 if role_skills_lower else 0
        
        # Calculate interest alignment
        desc_words = set(w.strip().lower() for w in r["description"].replace(",", " ").split() if len(w.strip()) > 2)
        matched_interests = user_interests & desc_words
        interest_score = min(25, len(matched_interests) * 5)
        
        # Industry alignment
        industry_score = 0
        if user_industry and (user_industry in r["category"].lower() or user_industry in role_title_lower):
            industry_score = 25
            
        total_score = round(skill_score + interest_score + industry_score, 2)
        # Cap score between 30 and 98 to keep it realistic
        final_score = max(35, min(98, total_score))
        
        # Calculate missing skills
        missing = [s for s in r["skills"] if s.lower() not in user_skills]
        
        # Parse recommendations from learning resources
        resources = [res.strip() for res in r["learning_resources"].split(",") if res.strip()]
        
        scored_roles.append({
            "title": r["title"],
            "category": r["category"],
            "match_score": final_score,
            "skills_gap": missing,
            "recommended_courses": resources[:2] or ["Practice key programming skills on LeetCode: https://leetcode.com/"],
            "roadmap": r["roadmap"]
        })
        
    # Sort and take top 5
    scored_roles.sort(key=lambda x: x["match_score"], reverse=True)
    return scored_roles[:5]
