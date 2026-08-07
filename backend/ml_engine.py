import os
import pickle
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split

def generate_synthetic_data(num_samples=500):
    """
    Generates synthetic placement readiness data for model training.
    Features:
    - coding_score (40 to 100)
    - aptitude_score (40 to 100)
    - communication_score (40 to 100)
    - project_count (0 to 6)
    - skill_match_percentage (10 to 100)
    """
    np.random.seed(42)
    coding_scores = np.random.randint(40, 101, size=num_samples)
    aptitude_scores = np.random.randint(40, 101, size=num_samples)
    communication_scores = np.random.randint(40, 101, size=num_samples)
    project_counts = np.random.randint(0, 7, size=num_samples)
    skill_match_percentages = np.random.randint(10, 101, size=num_samples)
    
    # Heuristic baseline calculation:
    # Coding: 30%, Aptitude: 25%, Comm: 15%, Projects: 4pts each (max 24), Skill Match: 20% (max 20)
    base_scores = (
        coding_scores * 0.30 +
        aptitude_scores * 0.25 +
        communication_scores * 0.15 +
        project_counts * 4.0 +
        skill_match_percentages * 0.20
    )
    
    # Add gaussian noise to simulate realistic class overlap and uncertainty
    noise = np.random.normal(0, 4, size=num_samples)
    final_scores = base_scores + noise
    
    # Class label: 1 if student composite score is high enough (placed / ready), else 0
    labels = (final_scores >= 65).astype(int)
    
    data = pd.DataFrame({
        'coding_score': coding_scores,
        'aptitude_score': aptitude_scores,
        'communication_score': communication_scores,
        'project_count': project_counts,
        'skill_match_percentage': skill_match_percentages,
        'placed': labels
    })
    return data

def train_and_save_model(model_path="instance/random_forest_model.pkl"):
    """
    Trains a Random Forest classifier on synthetic data and serializes it.
    """
    print("Generating training dataset...")
    df = generate_synthetic_data(600)
    
    X = df[['coding_score', 'aptitude_score', 'communication_score', 'project_count', 'skill_match_percentage']]
    y = df['placed']
    
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    
    # Using Random Forest as recommended
    model = RandomForestClassifier(n_estimators=100, max_depth=6, random_state=42)
    model.fit(X_train, y_train)
    
    train_acc = model.score(X_train, y_train)
    test_acc = model.score(X_test, y_test)
    print(f"Model trained successfully. Train Accuracy: {train_acc:.2f}, Test Accuracy: {test_acc:.2f}")
    
    # Create target directory if it doesn't exist
    os.makedirs(os.path.dirname(os.path.abspath(model_path)), exist_ok=True)
    
    with open(model_path, 'wb') as f:
        pickle.dump(model, f)
        
    return model

def load_or_train_model(model_path="instance/random_forest_model.pkl"):
    """
    Loads model from disk, or trains a new one if it is missing.
    """
    if os.path.exists(model_path):
        try:
            with open(model_path, 'rb') as f:
                model = pickle.load(f)
                return model
        except Exception as e:
            print(f"Failed to load model: {e}. Re-training model...")
            
    return train_and_save_model(model_path)

def predict_readiness(model, coding_score, aptitude_score, communication_score, project_count, skill_match_percentage):
    """
    Predicts the probability of placement readiness (0 to 100%) and returns the label.
    """
    features = pd.DataFrame([{
        'coding_score': float(coding_score),
        'aptitude_score': float(aptitude_score),
        'communication_score': float(communication_score),
        'project_count': int(project_count),
        'skill_match_percentage': float(skill_match_percentage)
    }])
    
    # Predict probabilities: [Prob(0), Prob(1)]
    probs = model.predict_proba(features)[0]
    readiness_score = round(probs[1] * 100, 2)
    
    if readiness_score >= 65:
        label = "Ready"
    elif readiness_score >= 40:
        label = "Needs Improvement"
    else:
        label = "Critical Action Required"
        
    return readiness_score, label
