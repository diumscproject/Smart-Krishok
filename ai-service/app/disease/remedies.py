"""Disease -> remedy knowledge base.

This is what ties the AI to the subsidy transaction. For every class the model can
output we list:

  * treatment_types     product categories that treat it (e.g. "fungicide").
  * active_ingredients  generic chemical names, lower-case, no brand names.
  * product_tags        stable machine tags. The backend can tag each approved product in
                        a scheme with the same tags (or match on active_ingredients) and
                        then show the farmer only approved products, from an authorized
                        dealer in his own zone, that actually have stock.

The service itself never decides which products a farmer may buy: that is the
backend's rule engine. We only say what kind of product treats the disease.

Sources: general extension guidance (BRRI / DAE Bangladesh, FAO, university extension
fact sheets). This is advisory text for a demo, not a prescription. Doses are left out
on purpose: the farmer must follow the product label and the local agriculture officer.
"""
from __future__ import annotations

from typing import TypedDict


class Remedy(TypedDict):
    crop: str
    disease: str
    disease_bn: str
    pathogen: str | None
    is_healthy: bool
    severity_hint: str
    treatment_types: list[str]
    active_ingredients: list[str]
    product_tags: list[str]
    advice_en: str
    advice_bn: str
    cultural_practices: list[str]


def _r(crop, disease, disease_bn, pathogen, treatment_types, ingredients, advice_en, advice_bn,
       practices, severity="moderate"):
    tags = sorted({f"treats:{t}" for t in treatment_types} | {f"ai:{i}" for i in ingredients})
    return Remedy(crop=crop, disease=disease, disease_bn=disease_bn, pathogen=pathogen,
                  is_healthy=False, severity_hint=severity, treatment_types=treatment_types,
                  active_ingredients=ingredients, product_tags=tags, advice_en=advice_en,
                  advice_bn=advice_bn, cultural_practices=practices)


def _healthy(crop, crop_bn):
    return Remedy(crop=crop, disease="Healthy", disease_bn=f"সুস্থ {crop_bn}", pathogen=None,
                  is_healthy=True, severity_hint="none", treatment_types=[], active_ingredients=[],
                  product_tags=[],
                  advice_en="No disease detected. No treatment needed; keep monitoring the crop.",
                  advice_bn="কোনো রোগ পাওয়া যায়নি। চিকিৎসার দরকার নেই, নিয়মিত ফসল পর্যবেক্ষণ করুন।",
                  cultural_practices=["Keep inspecting leaves weekly", "Use balanced fertiliser"])


REMEDIES: dict[str, Remedy] = {
    "potato_early_blight": _r(
        "potato", "Early blight", "আলুর আগাম ধসা রোগ", "Alternaria solani",
        ["fungicide"], ["mancozeb", "chlorothalonil", "difenoconazole", "azoxystrobin"],
        "Spray a protective fungicide (mancozeb or chlorothalonil); use difenoconazole or azoxystrobin if it spreads.",
        "ম্যানকোজেব বা ক্লোরোথ্যালোনিল জাতীয় ছত্রাকনাশক স্প্রে করুন।",
        ["Remove infected lower leaves", "Avoid overhead irrigation", "Rotate crops"]),
    "potato_late_blight": _r(
        "potato", "Late blight", "আলুর নাবি ধসা রোগ", "Phytophthora infestans",
        ["fungicide"], ["mancozeb", "metalaxyl", "cymoxanil", "dimethomorph"],
        "Act fast: spray a systemic fungicide (metalaxyl + mancozeb or cymoxanil + mancozeb) and repeat as the label says.",
        "দ্রুত মেটালেক্সিল+ম্যানকোজেব বা সাইমক্সানিল+ম্যানকোজেব ছত্রাকনাশক স্প্রে করুন।",
        ["Stop irrigation during outbreaks", "Destroy infected plants", "Use certified seed tubers"],
        severity="high"),
    "tomato_early_blight": _r(
        "tomato", "Early blight", "টমেটোর আগাম ধসা রোগ", "Alternaria solani",
        ["fungicide"], ["mancozeb", "chlorothalonil", "difenoconazole", "azoxystrobin"],
        "Spray mancozeb or chlorothalonil; switch to difenoconazole or azoxystrobin if it keeps spreading.",
        "ম্যানকোজেব বা ক্লোরোথ্যালোনিল ছত্রাকনাশক স্প্রে করুন।",
        ["Stake plants for airflow", "Remove infected leaves", "Mulch the soil"]),
    "tomato_late_blight": _r(
        "tomato", "Late blight", "টমেটোর নাবি ধসা রোগ", "Phytophthora infestans",
        ["fungicide"], ["mancozeb", "metalaxyl", "cymoxanil", "dimethomorph"],
        "Spray metalaxyl + mancozeb or cymoxanil + mancozeb quickly; the disease spreads in cool wet weather.",
        "দ্রুত মেটালেক্সিল+ম্যানকোজেব ছত্রাকনাশক স্প্রে করুন।",
        ["Remove and destroy infected plants", "Avoid wetting leaves"], severity="high"),
    "tomato_bacterial_spot": _r(
        "tomato", "Bacterial spot", "টমেটোর ব্যাকটেরিয়াজনিত দাগ রোগ", "Xanthomonas spp.",
        ["bactericide"], ["copper oxychloride", "copper hydroxide", "mancozeb"],
        "Spray a copper-based bactericide (copper oxychloride or copper hydroxide), often mixed with mancozeb.",
        "কপার অক্সিক্লোরাইড জাতীয় ব্যাকটেরিয়ানাশক স্প্রে করুন।",
        ["Use disease-free seed", "Do not work in wet fields", "Rotate crops"]),
    "tomato_leaf_mold": _r(
        "tomato", "Leaf mold", "টমেটোর পাতার ছাঁচ রোগ", "Passalora fulva",
        ["fungicide"], ["chlorothalonil", "mancozeb", "copper oxychloride"],
        "Improve airflow and spray chlorothalonil or mancozeb.",
        "বাতাস চলাচল বাড়ান এবং ক্লোরোথ্যালোনিল বা ম্যানকোজেব স্প্রে করুন।",
        ["Reduce humidity", "Space plants wider", "Remove infected leaves"], severity="low"),
    "corn_common_rust": _r(
        "maize", "Common rust", "ভুট্টার মরিচা রোগ", "Puccinia sorghi",
        ["fungicide"], ["propiconazole", "tebuconazole", "azoxystrobin"],
        "Spray a triazole fungicide (propiconazole or tebuconazole) or azoxystrobin when pustules appear.",
        "প্রোপিকোনাজল বা টেবুকোনাজল জাতীয় ছত্রাকনাশক স্প্রে করুন।",
        ["Grow resistant varieties", "Plant early"]),
    "corn_northern_leaf_blight": _r(
        "maize", "Northern leaf blight", "ভুট্টার পাতা ঝলসানো রোগ", "Exserohilum turcicum",
        ["fungicide"], ["propiconazole", "azoxystrobin", "mancozeb"],
        "Spray propiconazole or azoxystrobin; mancozeb works as a protectant.",
        "প্রোপিকোনাজল বা অ্যাজক্সিস্ট্রবিন ছত্রাকনাশক স্প্রে করুন।",
        ["Rotate with non-maize crops", "Plough in crop residue"]),
    "rice_bacterial_leaf_blight": _r(
        "rice", "Bacterial leaf blight", "ধানের পাতা পোড়া রোগ", "Xanthomonas oryzae pv. oryzae",
        ["fertiliser", "bactericide"], ["potassium chloride", "copper oxychloride"],
        "Stop extra urea, apply potash (MoP) fertiliser, drain the field for a few days. "
        "Copper bactericide gives limited control.",
        "ইউরিয়া সার বন্ধ রাখুন, পটাশ (এমওপি) সার দিন, কয়েক দিন জমির পানি সরিয়ে দিন।",
        ["Avoid excess nitrogen", "Drain and dry the field", "Use resistant varieties"],
        severity="high"),
    "rice_brown_spot": _r(
        "rice", "Brown spot", "ধানের বাদামী দাগ রোগ", "Bipolaris oryzae",
        ["fungicide", "fertiliser"], ["propiconazole", "mancozeb", "potassium chloride"],
        "Correct soil nutrition (potash, balanced NPK) and spray propiconazole or mancozeb if severe.",
        "পটাশসহ সুষম সার দিন; বেশি হলে প্রোপিকোনাজল বা ম্যানকোজেব স্প্রে করুন।",
        ["Use treated seed", "Balanced fertiliser, especially potash"]),
    "rice_leaf_smut": _r(
        "rice", "Leaf smut", "ধানের পাতার কালো দাগ (স্মাট) রোগ", "Entyloma oryzae",
        ["fungicide"], ["propiconazole", "copper oxychloride"],
        "Usually minor. Spray propiconazole if it spreads; avoid excess nitrogen.",
        "সাধারণত ক্ষতি কম। ছড়ালে প্রোপিকোনাজল স্প্রে করুন, অতিরিক্ত ইউরিয়া দেবেন না।",
        ["Plough in stubble after harvest", "Avoid excess nitrogen"], severity="low"),
    "potato_healthy": _healthy("potato", "আলু"),
    "tomato_healthy": _healthy("tomato", "টমেটো"),
    "corn_healthy": _healthy("maize", "ভুট্টা"),
}


# Our class label -> the backend's disease_code (PlantVillage folder names as published,
# plus "Rice___<Disease>"). The backend matches case-insensitively.
BACKEND_CODES: dict[str, str] = {
    "potato_early_blight": "Potato___Early_blight",
    "potato_late_blight": "Potato___Late_blight",
    "potato_healthy": "Potato___healthy",
    "tomato_early_blight": "Tomato___Early_blight",
    "tomato_late_blight": "Tomato___Late_blight",
    "tomato_bacterial_spot": "Tomato___Bacterial_spot",
    "tomato_leaf_mold": "Tomato___Leaf_Mold",
    "tomato_healthy": "Tomato___healthy",
    "corn_common_rust": "Corn_(maize)___Common_rust_",
    "corn_northern_leaf_blight": "Corn_(maize)___Northern_Leaf_Blight",
    "corn_healthy": "Corn_(maize)___healthy",
    "rice_bacterial_leaf_blight": "Rice___Bacterial_leaf_blight",
    "rice_brown_spot": "Rice___Brown_spot",
    "rice_leaf_smut": "Rice___Leaf_smut",
}


def remedy_for(label: str) -> Remedy:
    try:
        return REMEDIES[label]
    except KeyError:
        raise KeyError(f"no remedy entry for class '{label}'") from None
