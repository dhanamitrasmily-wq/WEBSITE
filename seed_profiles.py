import secrets

from werkzeug.security import generate_password_hash

from app import app, get_db, utc_now


SAMPLE_PROFILES = (
    {
        "slug": "ananya",
        "name": "Ananya Desai",
        "gender": "Woman",
        "age": 28,
        "city": "Mumbai",
        "profession": "Architect",
        "education": "Master's in Architecture",
        "about": "I enjoy thoughtful design, coastal walks, and cooking for friends. I hope to build a kind, curious partnership.",
        "family_details": "A close-knit family that values kindness, learning, and time together.",
        "partner_preferences": "Looking for someone thoughtful, warm, and ready to grow together.",
        "photo": "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "rohan",
        "name": "Rohan Mehta",
        "gender": "Man",
        "age": 31,
        "city": "Bengaluru",
        "profession": "Product Designer",
        "education": "Bachelor's in Design",
        "about": "Creative at work and happiest outdoors. I like new trails, road-trip playlists, and honest conversations.",
        "family_details": "A supportive family who enjoy weekend breakfasts and outdoor trips.",
        "partner_preferences": "Hoping to meet a kind, curious partner who values laughter and teamwork.",
        "photo": "https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "meera",
        "name": "Meera Nair",
        "gender": "Woman",
        "age": 26,
        "city": "Chennai",
        "profession": "Doctor",
        "education": "MBBS",
        "about": "A doctor who loves old bookstores, trying new recipes, and making an ordinary day feel special.",
        "family_details": "A warm family that values education, service, and being there for one another.",
        "partner_preferences": "A caring, communicative person who respects family and independence.",
        "photo": "https://images.unsplash.com/photo-1524504388940-b1c1722653e1?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "kabir",
        "name": "Kabir Singh",
        "gender": "Man",
        "age": 34,
        "city": "Pune",
        "profession": "Entrepreneur",
        "education": "MBA",
        "about": "Building a small business and learning to cook. My happy place is a quiet mountain morning.",
        "family_details": "A welcoming family who love hosting and spending time together.",
        "partner_preferences": "Someone warm and grounded who believes partnership is teamwork.",
        "photo": "https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "ishita",
        "name": "Ishita Roy",
        "gender": "Woman",
        "age": 32,
        "city": "Hyderabad",
        "profession": "Teacher",
        "education": "Master's in Education",
        "about": "Teaching keeps me inspired; travel keeps me curious. I love weekend markets and family dinners.",
        "family_details": "A close family who encouraged curiosity, kindness, and open conversations.",
        "partner_preferences": "Hoping to meet an open-minded partner who values everyday thoughtfulness.",
        "photo": "https://images.unsplash.com/photo-1517841905240-472988babdf9?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "arjun",
        "name": "Arjun Patel",
        "gender": "Man",
        "age": 29,
        "city": "Ahmedabad",
        "profession": "Finance Analyst",
        "education": "Chartered Accountant",
        "about": "Numbers for work, music for everything else. I enjoy late breakfasts and discovering local food.",
        "family_details": "An easy-going family who enjoy music, shared meals, and short road trips.",
        "partner_preferences": "Looking for someone sincere who values kindness and honest communication.",
        "photo": "https://images.unsplash.com/photo-1504593811423-6dd665756598?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "priya",
        "name": "Priya Sharma",
        "gender": "Woman",
        "age": 24,
        "city": "Lucknow",
        "profession": "Nutritionist",
        "education": "Master's in Nutrition",
        "about": "I love family recipes, morning walks, and finding small ways to make people feel cared for.",
        "family_details": "A close family who make time for shared meals and celebrations.",
        "partner_preferences": "Hoping to meet someone kind, supportive, and emotionally thoughtful.",
        "photo": "https://images.unsplash.com/photo-1524250502761-1ac6f2e30d43?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "neil",
        "name": "Neil D'Souza",
        "gender": "Man",
        "age": 25,
        "city": "Goa",
        "profession": "Marine Biologist",
        "education": "Master's in Marine Science",
        "about": "The ocean is my office. I enjoy photography, thoughtful conversations, and cooking for friends.",
        "family_details": "A small, supportive family who love the coast and spending time together.",
        "partner_preferences": "Looking for someone warm, curious, and open to new adventures.",
        "photo": "https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "farah",
        "name": "Farah Khan",
        "gender": "Woman",
        "age": 23,
        "city": "Bhopal",
        "profession": "Architectural Associate",
        "education": "Bachelor's in Architecture",
        "about": "I love old buildings, sketchbooks, and unhurried evenings with family and friends.",
        "family_details": "A supportive family who value honesty, compassion, and learning.",
        "partner_preferences": "A thoughtful, respectful partner who values family and open communication.",
        "photo": "https://images.unsplash.com/photo-1526510747491-58f928ec870f?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "aditya",
        "name": "Aditya Kulkarni",
        "gender": "Man",
        "age": 27,
        "city": "Nagpur",
        "profession": "Software Developer",
        "education": "Bachelor's in Computer Science",
        "about": "A builder at heart, happiest over a board game, a good book, or a weekend drive.",
        "family_details": "A close family who enjoy road trips and cooking together.",
        "partner_preferences": "Someone genuine and kind who enjoys both quiet weekends and new experiences.",
        "photo": "https://images.unsplash.com/photo-1501196354995-cbb51c65aaea?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "leela",
        "name": "Leela Joshi",
        "gender": "Woman",
        "age": 37,
        "city": "Indore",
        "profession": "Public Health Specialist",
        "education": "Master's in Public Health",
        "about": "I care about community, good food, and the everyday rituals that bring people together.",
        "family_details": "One of three siblings in a close-knit family.",
        "partner_preferences": "An emotionally generous, independent person who believes in building a partnership.",
        "photo": "https://images.unsplash.com/photo-1508214751196-bcfd4ca60f91?auto=format&fit=crop&w=800&q=80",
    },
    {
        "slug": "sameer",
        "name": "Sameer Shah",
        "gender": "Man",
        "age": 39,
        "city": "Surat",
        "profession": "Business Consultant",
        "education": "MBA in Marketing",
        "about": "I enjoy mentoring small businesses, discovering regional food, and making time for friends.",
        "family_details": "A welcoming family who value warmth, honesty, and shared time.",
        "partner_preferences": "A sincere, communicative partner ready to create a calm and joyful life.",
        "photo": "https://images.unsplash.com/photo-1519345182560-3f2917c472ef?auto=format&fit=crop&w=800&q=80",
    },
)


def seed_demo_profiles():
    with app.app_context():
        db = get_db()
        created = 0
        try:
            for profile in SAMPLE_PROFILES:
                email = f"sample-{profile['slug']}@example.invalid"
                user = db.execute(
                    "SELECT id FROM users WHERE email = ?", (email,)
                ).fetchone()
                if user:
                    existing_profile = db.execute(
                        "SELECT id FROM profiles WHERE user_id = ?", (user["id"],)
                    ).fetchone()
                    user_id = user["id"]
                else:
                    existing_profile = None
                    cursor = db.execute(
                        "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                        (email, generate_password_hash(secrets.token_urlsafe(32)), utc_now()),
                    )
                    user_id = cursor.lastrowid

                now = utc_now()
                if existing_profile:
                    profile_id = existing_profile["id"]
                else:
                    cursor = db.execute(
                        """INSERT INTO profiles
                           (user_id, is_demo, name, gender, age, city, profession, education, religion,
                            marital_status, height, about, family_details, partner_preferences,
                            created_at, updated_at)
                           VALUES (?, 1, ?, ?, ?, ?, ?, ?, '', 'Never married', '', ?, ?, ?, ?, ?)""",
                        (
                            user_id,
                            profile["name"],
                            profile["gender"],
                            profile["age"],
                            profile["city"],
                            profile["profession"],
                            profile["education"],
                            profile["about"],
                            profile["family_details"],
                            profile["partner_preferences"],
                            now,
                            now,
                        ),
                    )
                    profile_id = cursor.lastrowid
                    created += 1
                db.execute(
                    """INSERT INTO profile_photos (profile_id, photo_url, position, created_at)
                       VALUES (?, ?, 0, ?)
                       ON CONFLICT(profile_id, position) DO UPDATE SET photo_url = excluded.photo_url""",
                    (profile_id, profile["photo"], now),
                )
            db.commit()
        except Exception:
            db.rollback()
            raise
        return created


if __name__ == "__main__":
    print(f"Added {seed_demo_profiles()} sample profiles.")
