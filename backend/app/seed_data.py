"""Static demo data: zones, products, scheme, dealers, farmers, disease→remedy map.

Kept deterministic so the demo script and tests can rely on the same names and phones.
"""
from datetime import date

ADMIN = {"username": "admin", "password": "admin123", "full_name": "DAE Subsidy Administrator"}

# code, name (upazila), district, division, lat, lon
ZONES = [
    ("DHK-SAV", "Savar", "Dhaka", "Dhaka", 23.8583, 90.2667),
    ("DHK-DHM", "Dhamrai", "Dhaka", "Dhaka", 23.9083, 90.2083),
    ("MYM-TRI", "Trishal", "Mymensingh", "Mymensingh", 24.5833, 90.3917),
    ("MYM-MUK", "Muktagacha", "Mymensingh", "Mymensingh", 24.7667, 90.2667),
    ("RAJ-PAB", "Paba", "Rajshahi", "Rajshahi", 24.4500, 88.6167),
    ("BOG-SHE", "Sherpur", "Bogura", "Rajshahi", 24.6667, 89.4167),
]

# sku, name, name_bn, category, unit, price (BDT), description
PRODUCTS = [
    ("FRT-UREA", "Urea", "ইউরিয়া", "FERTILISER", "bag (50 kg)", "1350.00", "Nitrogen fertiliser, 46% N"),
    ("FRT-TSP", "TSP (Triple Super Phosphate)", "টিএসপি", "FERTILISER", "bag (50 kg)", "1350.00", "Phosphate fertiliser"),
    ("FRT-MOP", "MoP (Muriate of Potash)", "এমওপি", "FERTILISER", "bag (50 kg)", "1000.00", "Potash fertiliser"),
    ("FRT-DAP", "DAP", "ডিএপি", "FERTILISER", "bag (50 kg)", "1050.00", "Di-ammonium phosphate"),
    ("FRT-GYPS", "Gypsum", "জিপসাম", "FERTILISER", "bag (20 kg)", "300.00", "Sulphur source"),
    ("FRT-ZINC", "Zinc Sulphate", "জিংক সালফেট", "FERTILISER", "packet (1 kg)", "180.00", "Micronutrient"),
    ("SED-BR28", "BRRI dhan28 seed", "ব্রি ধান২৮ বীজ", "SEED", "bag (10 kg)", "550.00", "Boro rice seed"),
    ("SED-BR89", "BRRI dhan89 seed", "ব্রি ধান৮৯ বীজ", "SEED", "bag (10 kg)", "600.00", "High-yield Boro rice seed"),
    ("SED-MAIZ", "Hybrid maize seed", "হাইব্রিড ভুট্টা বীজ", "SEED", "packet (1 kg)", "450.00", "Hybrid maize"),
    ("SED-POTA", "Potato seed tuber (Diamant)", "আলু বীজ", "SEED", "bag (40 kg)", "1600.00", "Certified seed potato"),
    ("SED-TOMA", "Tomato seed (BARI Tomato-14)", "টমেটো বীজ", "SEED", "packet (10 g)", "120.00", "Winter tomato"),
    ("PST-MANC", "Mancozeb 80 WP", "ম্যানকোজেব", "PESTICIDE", "packet (500 g)", "260.00", "Contact fungicide: blights, leaf spots"),
    ("PST-COPR", "Copper Oxychloride 50 WP", "কপার অক্সিক্লোরাইড", "PESTICIDE", "packet (500 g)", "240.00", "Bactericide/fungicide: bacterial spot, blight"),
    ("PST-TRIC", "Tricyclazole 75 WP", "ট্রাইসাইক্লাজোল", "PESTICIDE", "packet (100 g)", "180.00", "Rice blast, brown spot"),
    ("PST-PROP", "Propiconazole 25 EC", "প্রোপিকোনাজল", "PESTICIDE", "bottle (100 ml)", "220.00", "Systemic fungicide: leaf smut, rust, sheath blight"),
    ("PST-AZOX", "Azoxystrobin 25 SC", "অ্যাজক্সিস্ট্রোবিন", "PESTICIDE", "bottle (100 ml)", "380.00", "Broad-spectrum fungicide"),
    ("PST-IMID", "Imidacloprid 20 SL", "ইমিডাক্লোপ্রিড", "PESTICIDE", "bottle (100 ml)", "160.00", "Insecticide: whitefly, hispa, aphids"),
    ("PST-ABAM", "Abamectin 1.8 EC", "অ্যাবামেকটিন", "PESTICIDE", "bottle (100 ml)", "200.00", "Miticide: spider mites"),
    ("PST-SULF", "Sulphur 80 WG", "সালফার", "PESTICIDE", "packet (500 g)", "150.00", "Powdery mildew"),
    # In the catalogue but NOT approved under the scheme -> demonstrates PRODUCT_NOT_APPROVED.
    ("PST-GLYP", "Glyphosate 41 SL (herbicide)", "গ্লাইফোসেট", "PESTICIDE", "bottle (1 L)", "650.00", "Not subsidised"),
]

SCHEME = {
    "code": "BORO-2026", "name": "Boro Season Input Subsidy 2026-27", "season": "Boro 2026-27",
    "start_date": date(2026, 11, 1), "end_date": date(2027, 5, 31), "subsidy_amount": "5000.00",
}
# sku -> max quantity per farmer per season
SCHEME_LIMITS = {
    "FRT-UREA": 3, "FRT-TSP": 2, "FRT-MOP": 2, "FRT-DAP": 2, "FRT-GYPS": 3, "FRT-ZINC": 4,
    "SED-BR28": 2, "SED-BR89": 2, "SED-MAIZ": 4, "SED-POTA": 1, "SED-TOMA": 5,
    "PST-MANC": 4, "PST-COPR": 4, "PST-TRIC": 4, "PST-PROP": 4, "PST-AZOX": 3, "PST-IMID": 4,
    "PST-ABAM": 3, "PST-SULF": 4,
}

# name, shop, phone, licence, zone code, status
DEALERS = [
    ("Abdul Karim", "Karim Krishi Bitan", "01711000001", "DAE-SAV-0001", "DHK-SAV", "AUTHORIZED"),
    ("Rahima Begum", "Rahima Sar O Beej Ghar", "01711000002", "DAE-SAV-0002", "DHK-SAV", "AUTHORIZED"),
    ("Jalal Uddin", "Jalal Traders", "01711000003", "DAE-SAV-0003", "DHK-SAV", "PENDING"),
    ("Mizanur Rahman", "Dhamrai Krishi Seba", "01711000004", "DAE-DHM-0001", "DHK-DHM", "AUTHORIZED"),
    ("Shafiqul Islam", "Trishal Agro Centre", "01711000005", "DAE-TRI-0001", "MYM-TRI", "AUTHORIZED"),
    ("Nurul Haque", "Haque Fertiliser House", "01711000006", "DAE-TRI-0002", "MYM-TRI", "SUSPENDED"),
    ("Anwar Hossain", "Muktagacha Beej Bhandar", "01711000007", "DAE-MUK-0001", "MYM-MUK", "AUTHORIZED"),
    ("Delwar Hossain", "Paba Krishi Ghar", "01711000008", "DAE-PAB-0001", "RAJ-PAB", "AUTHORIZED"),
    ("Kamrul Hasan", "Sherpur Agri Mart", "01711000009", "DAE-SHE-0001", "BOG-SHE", "AUTHORIZED"),
]

# name, name_bn, phone, smartphone, zone, village, acres, crops
FARMERS = [
    ("Rafiqul Islam", "রফিকুল ইসলাম", "01811000001", True, "DHK-SAV", "Birulia", "1.50", ["rice", "potato"]),
    ("Morium Akter", "মরিয়ম আক্তার", "01911000002", False, "DHK-SAV", "Aminbazar", "0.80", ["rice"]),
    ("Habibur Rahman", "হাবিবুর রহমান", "01811000003", True, "DHK-SAV", "Tetuljhora", "2.20", ["rice", "tomato"]),
    ("Sufia Khatun", "সুফিয়া খাতুন", "01911000004", False, "DHK-SAV", "Bhakurta", "0.60", ["tomato"]),
    ("Abul Kalam", "আবুল কালাম", "01811000005", True, "DHK-DHM", "Kulla", "1.75", ["rice", "maize"]),
    ("Nasima Begum", "নাসিমা বেগম", "01911000006", False, "DHK-DHM", "Sombhag", "0.90", ["rice"]),
    ("Mokbul Hossain", "মকবুল হোসেন", "01811000007", True, "MYM-TRI", "Dhanikhola", "2.50", ["rice", "potato"]),
    ("Rokeya Parvin", "রোকেয়া পারভীন", "01911000008", False, "MYM-TRI", "Bailor", "1.10", ["rice"]),
    ("Shahidul Alam", "শহিদুল আলম", "01811000009", True, "MYM-TRI", "Kanihari", "3.00", ["rice", "maize"]),
    ("Jahanara Khatun", "জাহানারা খাতুন", "01911000010", False, "MYM-MUK", "Kashimpur", "0.70", ["potato"]),
    ("Idris Ali", "ইদ্রিস আলী", "01811000011", True, "MYM-MUK", "Dulla", "1.40", ["rice", "tomato"]),
    ("Saleha Begum", "সালেহা বেগম", "01911000012", False, "MYM-MUK", "Ghoga", "0.50", ["rice"]),
    ("Golam Mostafa", "গোলাম মোস্তফা", "01811000013", True, "RAJ-PAB", "Harian", "2.80", ["rice", "potato"]),
    ("Anowara Bibi", "আনোয়ারা বিবি", "01911000014", False, "RAJ-PAB", "Damkura", "1.00", ["potato", "tomato"]),
    ("Mojibur Rahman", "মজিবুর রহমান", "01811000015", True, "RAJ-PAB", "Parila", "1.90", ["rice", "maize"]),
    ("Kulsum Akter", "কুলসুম আক্তার", "01911000016", False, "BOG-SHE", "Khamarkandi", "0.85", ["rice"]),
    ("Tofazzal Hossain", "তোফাজ্জল হোসেন", "01811000017", True, "BOG-SHE", "Kusumbi", "2.10", ["rice", "potato"]),
    ("Halima Khatun", "হালিমা খাতুন", "01911000018", False, "BOG-SHE", "Mirzapur", "0.65", ["maize"]),
    ("Babul Mia", "বাবুল মিয়া", "01911000019", False, "DHK-SAV", "Kaundia", "1.20", ["rice"]),
    # Suspended: demonstrates FARMER_INACTIVE.
    ("Sirajul Haque", "সিরাজুল হক", "01811000020", True, "DHK-SAV", "Hemayetpur", "1.00", ["rice"]),
]
SUSPENDED_FARMER_PHONES = {"01811000020"}

# Dealer stock overrides: (dealer phone, sku) -> qty. Default stock otherwise.
STOCK_OVERRIDES = {
    ("01711000001", "FRT-MOP"): 0,     # Karim Krishi Bitan is out of MoP -> OUT_OF_STOCK demo
    ("01711000001", "SED-POTA"): 0,
    ("01711000004", "PST-TRIC"): 0,
}

# PlantVillage (38 classes, labels as published) + rice leaf disease classes.
# code, crop, display name, remedy, product skus
DISEASES = [
    ("Tomato___Late_blight", "tomato", "Tomato late blight",
     "Remove and destroy infected leaves. Spray Mancozeb 80 WP (2 g/L) every 7 days; in heavy infection alternate with Azoxystrobin. Avoid overhead irrigation.",
     ["PST-MANC", "PST-AZOX"]),
    ("Tomato___Early_blight", "tomato", "Tomato early blight",
     "Remove lower infected leaves, mulch the soil. Spray Mancozeb 80 WP (2 g/L) at 10-day intervals.",
     ["PST-MANC", "PST-AZOX"]),
    ("Tomato___Bacterial_spot", "tomato", "Tomato bacterial spot",
     "Use clean seed, remove infected plants. Spray Copper Oxychloride 50 WP (4 g/L).", ["PST-COPR"]),
    ("Tomato___Leaf_Mold", "tomato", "Tomato leaf mould",
     "Improve ventilation, reduce humidity. Spray Mancozeb or Copper Oxychloride.", ["PST-MANC", "PST-COPR"]),
    ("Tomato___Septoria_leaf_spot", "tomato", "Tomato Septoria leaf spot",
     "Remove infected leaves; spray Mancozeb 80 WP (2 g/L).", ["PST-MANC"]),
    ("Tomato___Spider_mites Two-spotted_spider_mite", "tomato", "Tomato spider mites",
     "Spray Abamectin 1.8 EC (1 ml/L) on leaf undersides; repeat after 7 days.", ["PST-ABAM"]),
    ("Tomato___Target_Spot", "tomato", "Tomato target spot",
     "Spray Azoxystrobin 25 SC (1 ml/L) or Mancozeb.", ["PST-AZOX", "PST-MANC"]),
    ("Tomato___Tomato_Yellow_Leaf_Curl_Virus", "tomato", "Tomato yellow leaf curl virus",
     "No cure for the virus. Uproot infected plants; control the whitefly vector with Imidacloprid 20 SL (0.5 ml/L).",
     ["PST-IMID"]),
    ("Tomato___Tomato_mosaic_virus", "tomato", "Tomato mosaic virus",
     "No chemical cure. Remove infected plants, disinfect tools, use resistant seed.", []),
    ("Tomato___healthy", "tomato", "Healthy tomato leaf", "No disease detected.", []),
    ("Potato___Early_blight", "potato", "Potato early blight",
     "Spray Mancozeb 80 WP (2 g/L) at 7–10 day intervals.", ["PST-MANC"]),
    ("Potato___Late_blight", "potato", "Potato late blight",
     "Urgent: spray Mancozeb 80 WP (2 g/L) preventively; on infection alternate with Azoxystrobin. Stop irrigation.",
     ["PST-MANC", "PST-AZOX"]),
    ("Potato___healthy", "potato", "Healthy potato leaf", "No disease detected.", []),
    ("Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "maize", "Maize grey leaf spot",
     "Spray Propiconazole 25 EC (0.5 ml/L); rotate crops.", ["PST-PROP", "PST-AZOX"]),
    ("Corn_(maize)___Common_rust_", "maize", "Maize common rust", "Spray Propiconazole 25 EC (0.5 ml/L).", ["PST-PROP"]),
    ("Corn_(maize)___Northern_Leaf_Blight", "maize", "Maize northern leaf blight",
     "Spray Propiconazole or Mancozeb at first symptoms.", ["PST-PROP", "PST-MANC"]),
    ("Corn_(maize)___healthy", "maize", "Healthy maize leaf", "No disease detected.", []),
    ("Pepper,_bell___Bacterial_spot", "pepper", "Pepper bacterial spot", "Spray Copper Oxychloride 50 WP (4 g/L).", ["PST-COPR"]),
    ("Pepper,_bell___healthy", "pepper", "Healthy pepper leaf", "No disease detected.", []),
    ("Rice___Bacterial_leaf_blight", "rice", "Rice bacterial leaf blight",
     "Drain the field for a few days, avoid excess urea. Spray Copper Oxychloride 50 WP (4 g/L).", ["PST-COPR"]),
    ("Rice___Brown_spot", "rice", "Rice brown spot",
     "Apply balanced fertiliser (potash). Spray Tricyclazole 75 WP (0.6 g/L) or Propiconazole.", ["PST-TRIC", "PST-PROP"]),
    ("Rice___Leaf_smut", "rice", "Rice leaf smut", "Spray Propiconazole 25 EC (1 ml/L).", ["PST-PROP"]),
    ("Rice___Leaf_blast", "rice", "Rice blast", "Spray Tricyclazole 75 WP (0.6 g/L); avoid excess nitrogen.", ["PST-TRIC"]),
    ("Rice___Hispa", "rice", "Rice hispa", "Clip and destroy infested leaf tips. Spray Imidacloprid 20 SL.", ["PST-IMID"]),
    ("Rice___healthy", "rice", "Healthy rice leaf", "No disease detected.", []),
    ("Apple___Apple_scab", "apple", "Apple scab", "Spray Mancozeb.", ["PST-MANC"]),
    ("Apple___Black_rot", "apple", "Apple black rot", "Prune infected wood; spray Mancozeb.", ["PST-MANC"]),
    ("Apple___Cedar_apple_rust", "apple", "Cedar apple rust", "Spray Propiconazole.", ["PST-PROP"]),
    ("Apple___healthy", "apple", "Healthy apple leaf", "No disease detected.", []),
    ("Blueberry___healthy", "blueberry", "Healthy blueberry leaf", "No disease detected.", []),
    ("Cherry_(including_sour)___Powdery_mildew", "cherry", "Cherry powdery mildew", "Spray Sulphur 80 WG (2 g/L).", ["PST-SULF"]),
    ("Cherry_(including_sour)___healthy", "cherry", "Healthy cherry leaf", "No disease detected.", []),
    ("Grape___Black_rot", "grape", "Grape black rot", "Spray Mancozeb.", ["PST-MANC"]),
    ("Grape___Esca_(Black_Measles)", "grape", "Grape esca", "Prune infected wood; no reliable chemical cure.", []),
    ("Grape___Leaf_blight_(Isariopsis_Leaf_Spot)", "grape", "Grape leaf blight", "Spray Copper Oxychloride.", ["PST-COPR"]),
    ("Grape___healthy", "grape", "Healthy grape leaf", "No disease detected.", []),
    ("Orange___Haunglongbing_(Citrus_greening)", "citrus", "Citrus greening",
     "No cure. Remove infected trees; control psyllids with Imidacloprid.", ["PST-IMID"]),
    ("Peach___Bacterial_spot", "peach", "Peach bacterial spot", "Spray Copper Oxychloride.", ["PST-COPR"]),
    ("Peach___healthy", "peach", "Healthy peach leaf", "No disease detected.", []),
    ("Raspberry___healthy", "raspberry", "Healthy raspberry leaf", "No disease detected.", []),
    ("Soybean___healthy", "soybean", "Healthy soybean leaf", "No disease detected.", []),
    ("Squash___Powdery_mildew", "squash", "Squash powdery mildew", "Spray Sulphur 80 WG (2 g/L).", ["PST-SULF"]),
    ("Strawberry___Leaf_scorch", "strawberry", "Strawberry leaf scorch", "Remove infected leaves; spray Mancozeb.", ["PST-MANC"]),
    ("Strawberry___healthy", "strawberry", "Healthy strawberry leaf", "No disease detected.", []),
]

# Past purchases to populate history: (farmer phone, actor 'farmer'|'dealer', dealer phone, [(sku, qty)])
PAST_PURCHASES = [
    ("01811000001", "farmer", "01711000001", [("FRT-UREA", 1), ("PST-MANC", 1)]),
    ("01911000002", "dealer", "01711000001", [("FRT-UREA", 1), ("SED-BR28", 1)]),
    ("01811000003", "farmer", "01711000002", [("FRT-TSP", 1), ("SED-TOMA", 2)]),
    ("01911000006", "dealer", "01711000004", [("FRT-UREA", 2)]),
    ("01811000007", "farmer", "01711000005", [("FRT-UREA", 1), ("FRT-MOP", 1), ("SED-POTA", 1)]),
    ("01911000010", "dealer", "01711000007", [("SED-POTA", 1), ("PST-MANC", 2)]),
    ("01811000013", "farmer", "01711000008", [("FRT-DAP", 1), ("FRT-GYPS", 2)]),
    ("01911000016", "dealer", "01711000009", [("FRT-UREA", 1), ("PST-TRIC", 1)]),
]
# Past rejections to populate the audit/rejection screens: (farmer phone, actor, dealer phone, items)
PAST_REJECTIONS = [
    ("01811000001", "farmer", "01711000004", [("FRT-UREA", 1)]),        # DEALER_OUT_OF_ZONE
    ("01911000002", "dealer", "01711000001", [("FRT-MOP", 1)]),          # OUT_OF_STOCK (+ restock alert)
    ("01811000003", "farmer", "01711000002", [("FRT-UREA", 5)]),         # SEASON_LIMIT_EXCEEDED
]
