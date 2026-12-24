"""Interests offered for each major.

Purdue.io has no list of majors, so this one is written by hand. An interest is
a phrase looked for in course titles and subject names, so word it the way
titles do. Run `python majors.py` after editing to see any interest that matches
no course in the database.

Majors with checked requirements are in requirements.py and colleges.py. College of
Science ones name a field in SCIENCE_INTERESTS; the others are listed in MAJORS.
"""
from requirements import PROGRAMS, SCIENCE

SCIENCE_INTERESTS = {
    "Actuarial Science": ["Actuarial", "Probability", "Finance", "Risk", "Regression", "Economics", "Time Series"],
    "Artificial Intelligence": ["Artificial Intelligence", "Machine Learning", "Robotics", "Ethics", "Cognitive", "Data Mining", "Neuroscience"],
    "Astrophysics": ["Astronomy", "Astrophysics", "Quantum", "Optics", "Particle", "Planetary", "Computational Physics"],
    "Biochemistry": ["Organic Chemistry", "Protein", "Metabolism", "Molecular Biology", "Genetics", "Cancer", "Drug"],
    "Biology": ["Genetics", "Ecology", "Neurobiology", "Microbiology", "Cell Biology", "Evolution", "Anatomy", "Disease"],
    "Biology Education": ["Biology", "Ecology", "Genetics", "Classroom", "Educational Technology", "Special Education"],
    "Chemistry": ["Organic Chemistry", "Analytical Chemistry", "Physical Chemistry", "Inorganic Chemistry", "Biochemistry", "Materials", "Spectroscopy"],
    "Chemistry Education": ["Chemistry", "Biochemistry", "Classroom", "Educational Technology", "Special Education"],
    "Computer Science": ["Machine Learning", "Artificial Intelligence", "Systems", "Security", "Algorithms", "Databases", "Graphics", "Software Engineering", "Networks", "Robotics"],
    "Data Science": ["Data Mining", "Machine Learning", "Statistics", "Probability", "Visualization", "Databases", "Artificial Intelligence", "Big Data"],
    "Earth Science": ["Geology", "Climate", "Atmospheric", "Planetary", "Oceanography", "Environmental", "Remote Sensing", "Water"],
    "Ecology": ["Ecology", "Evolution", "Conservation", "Wildlife", "Plant", "Climate", "Animal Behavior"],
    "Health": ["Disease", "Anatomy", "Physiology", "Public Health", "Nutrition", "Cancer", "Medical", "Ethics"],
    "Mathematics": ["Algebra", "Analysis", "Differential Equations", "Probability", "Geometry", "Number Theory", "Topology", "Actuarial"],
    "Mathematics Education": ["Algebra", "Geometry", "Statistics", "Classroom", "Educational Technology", "Special Education"],
    "Microbiology": ["Microbiology", "Bacteria", "Disease", "Immunology", "Genetics", "Food Safety", "Molecular Biology"],
    "Neurobiology": ["Neurobiology", "Neuroscience", "Physiology", "Anatomy", "Cognitive", "Disease", "Animal Behavior"],
    "Physics": ["Quantum", "Astronomy", "Optics", "Mechanics", "Electricity", "Particle", "Thermal", "Computational Physics"],
    "Physics Education": ["Physics", "Astronomy", "Mechanics", "Classroom", "Educational Technology", "Special Education"],
    "Statistics": ["Probability", "Regression", "Statistical Methods", "Experimental Design", "Data Science", "Machine Learning", "Actuarial", "Time Series"],
}

MAJORS = {
    "Accounting": ["Financial Accounting", "Tax", "Audit", "Managerial Accounting", "Legal", "Finance", "Data Analytics"],
    "Aeronautical and Astronautical Engineering": ["Aerodynamics", "Propulsion", "Orbit", "Spacecraft", "Aircraft Design", "Structures", "Control Systems"],
    "Agricultural Engineering": ["Machine Design", "Hydraulic", "Soil", "Water", "Sensors", "Energy", "Farm"],
    "Agricultural Systems Management": ["Farm", "Precision", "Machinery", "Data", "Safety", "Agribusiness", "Soil"],
    "Agricultural Economics": ["Agribusiness", "Farm", "Commodity", "Policy", "Marketing", "Finance", "Sustainable"],
    "Animal Sciences": ["Animal Nutrition", "Genetics", "Reproduction", "Animal Behavior", "Physiology", "Veterinary", "Meat"],
    "Anthropology": ["Archaeology", "Human Evolution", "Culture", "Gender", "Medical Anthropology", "Language", "Forensic"],
    "Art History": ["Art History", "Photography", "Design", "Drawing", "Ancient", "Modern Art", "Architecture"],
    "Aviation Technology": ["Flight", "Aviation Safety", "Airport", "Aircraft Systems", "Air Transportation", "Aviation Management"],
    "Biochemistry": ["Organic Chemistry", "Protein", "Metabolism", "Molecular Biology", "Genetics", "Cancer", "Drug"],
    "Biological Engineering": ["Bioprocess", "Pharmaceutical", "Food Processing", "Molecular Biology", "Biochemistry", "Microbiology", "Sustainable"],
    "Biomedical Engineering": ["Biomechanics", "Imaging", "Biomaterials", "Medical Device", "Neural", "Tissue", "Physiology"],
    "Chemical Engineering": ["Thermodynamics", "Reaction Engineering", "Process Control", "Polymer", "Energy", "Pharmaceutical", "Transport"],
    "Civil Engineering": ["Structural", "Transportation", "Geotechnical", "Water", "Construction", "Concrete", "Environmental"],
    "Communication": ["Public Relations", "Journalism", "Media", "Advertising", "Health Communication", "Persuasion", "Film"],
    "Computer and Information Technology": ["Networking", "Cybersecurity", "Database", "Systems Analysis", "Web", "Cloud", "Project Management"],
    "Computer Graphics Technology": ["Animation", "Game", "User Experience", "Visualization", "Web", "Virtual", "Visual Effects"],
    "Construction Management": ["Estimating", "Scheduling", "Construction Safety", "Residential", "Concrete", "Project Management", "Real Estate"],
    "Creative Writing": ["Creative Writing", "Poetry", "Fiction", "Playwriting", "Screenwriting", "American Literature"],
    "Dance": ["Dance", "Choreography", "Ballet", "Jazz", "Acting", "Music", "Anatomy"],
    "Digital Criminology": ["Cybersecurity", "Crime", "Forensic", "Law", "Database", "Psychology", "Networking"],
    "Economics": ["Microeconomics", "Macroeconomics", "Econometrics", "Game Theory", "International", "Labor", "Public Policy", "Finance"],
    "Education": ["Literacy", "Special Education", "Classroom", "Educational Technology", "Mathematics", "Science", "Child Development"],
    "Electrical and Computer Engineering": ["Circuits", "Signals", "Semiconductor", "Embedded", "Power", "Machine Learning", "Communications", "Robotics", "Computer Architecture"],
    "English": ["Creative Writing", "Shakespeare", "Poetry", "Fiction", "American Literature", "Linguistics", "Film", "Professional Writing"],
    "English (Global)": ["Linguistics", "American Literature", "World Literature", "Film", "Culture", "Shakespeare"],
    "Environmental and Natural Resources Engineering": ["Water Quality", "Soil", "Hydrology", "Ecology", "Climate", "Sustainable", "Conservation"],
    "Environmental and Ecological Engineering": ["Sustainability", "Water", "Air Quality", "Climate", "Energy", "Ecology", "Life Cycle"],
    "Film and Video": ["Film", "Screenwriting", "Cinema", "Video", "Documentary", "Theatre", "Sound"],
    "Finance": ["Investment", "Corporate Finance", "Real Estate", "Banking", "Derivatives", "Financial Modeling", "Accounting"],
    "French": ["French", "France", "Linguistics", "European History", "Translation", "Film"],
    "German": ["German", "Germany", "Linguistics", "European History", "Translation", "Film"],
    "Food Science": ["Food Chemistry", "Food Safety", "Food Processing", "Microbiology", "Nutrition", "Wine", "Packaging"],
    "Health and Kinesiology": ["Exercise Physiology", "Biomechanics", "Sport", "Anatomy", "Motor", "Nutrition", "Public Health"],
    "History": ["American History", "European History", "War", "Ancient", "Asia", "Africa", "Science", "Law"],
    "Hospitality and Tourism Management": ["Hotel", "Restaurant", "Tourism", "Event", "Wine", "Marketing"],
    "Industrial Engineering": ["Operations Research", "Optimization", "Human Factors", "Manufacturing", "Supply Chain", "Statistics", "Simulation"],
    "Law and Society": ["Law", "Crime", "Policy", "Inequality", "Human Rights", "Political Philosophy", "Juvenile"],
    "Marketing": ["Consumer Behavior", "Marketing Research", "Digital Marketing", "Sales", "Advertising", "Brand", "Analytics"],
    "Materials Engineering": ["Polymer", "Ceramic", "Metal", "Semiconductor", "Corrosion", "Nano", "Mechanical Behavior"],
    "Mechanical Engineering": ["Thermodynamics", "Fluid Mechanics", "Heat Transfer", "Robotics", "Machine Design", "Vibration", "Manufacturing", "Control Systems", "Automotive"],
    "Nuclear Engineering": ["Reactor", "Radiation", "Nuclear Materials", "Fusion", "Thermal Hydraulics", "Energy"],
    "Nursing": ["Pediatric", "Mental Health", "Adult Health", "Community Health", "Pharmacology", "Leadership", "Nutrition"],
    "Pharmaceutical Sciences": ["Drug", "Organic Chemistry", "Biochemistry", "Immunology", "Disease", "Physiology", "Pharmaceutical"],
    "Pharmacy (PharmD)": ["Drug", "Patient", "Public Health", "Disease", "Health Policy", "Leadership", "Nutrition"],
    "Professional Writing": ["Technical Writing", "Professional Writing", "Editing", "Rhetoric", "Digital", "Research", "Media"],
    "Philosophy": ["Ethics", "Logic", "Mind", "Religion", "Political Philosophy", "Law", "Ancient Philosophy"],
    "Political Science": ["International Relations", "American Politics", "Law", "Public Policy", "Human Rights", "Environmental Policy", "Elections"],
    "Psychology": ["Abnormal Psychology", "Social Psychology", "Cognitive", "Child Development", "Neuroscience", "Personality", "Clinical", "Statistics"],
    "Public Health": ["Epidemiology", "Global Health", "Health Policy", "Nutrition", "Environmental Health", "Disease", "Community Health"],
    "Sociology": ["Crime", "Gender", "Inequality", "Family", "Social Problems", "Law", "Religion"],
    "Spanish": ["Spanish", "Latin American", "Linguistics", "Translation", "Culture", "Film"],
    "Studio Arts and Technology": ["Drawing", "Painting", "Photography", "Ceramics", "Sculpture", "Printmaking", "Digital"],
    "Veterinary Technology (online associate)": ["Animal Behavior", "Veterinary", "Animal Nutrition", "Anatomy", "Equine", "Laboratory Animal"],
    "Supply Chain Management": ["Logistics", "Operations Management", "Procurement", "Analytics", "Project Management", "Global Supply Chain"],
    "Theatre": ["Acting", "Stage", "Scenic Design", "Lighting", "Directing", "Playwriting", "Dance"],
    "Undecided": ["Computing", "Psychology", "Business", "Biology", "History", "Writing", "Film", "Music", "Data Science", "Environment", "Design", "Languages"],
}
MAJORS |= {name: SCIENCE_INTERESTS[program["interests"]] for name, program in PROGRAMS.items() if program["college"] == SCIENCE}


def main():
    from db import db
    from recommend import ARRANGED, match

    courses = [
        c for c in db.offerings.find()
        if not {s["type"] for k in c["classes"] for s in k["sections"]} <= ARRANGED
    ]
    interests = sorted({i for names in MAJORS.values() for i in names})
    empty = [i for i in interests if not any(match(i, c) == 1 for c in courses)]
    print(f"{len(interests) - len(empty)} of {len(interests)} interests match a course.")
    for i in empty:
        print(f"  no match: {i} ({', '.join(m for m, names in MAJORS.items() if i in names)})")


if __name__ == "__main__":
    main()
