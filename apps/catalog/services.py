import re
import json
import base64
from dataclasses import dataclass
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

import pytesseract
import requests
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from openai import OpenAI
from openai import OpenAIError
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from pytesseract import TesseractNotFoundError
from redis.exceptions import RedisError

from .constants import CHECK_TYPE_OCR, CHECK_TYPE_PRODUCT, DOUBTFUL, HALAL, HARAM, UNKNOWN
from .models import (
    Brand,
    ExternalProductCache,
    FavoriteItem,
    Ingredient,
    OCRIngredientResult,
    Product,
    ProductAlternative,
    ProductIngredient,
    SearchHistory,
)
from .constants import (
    CHECK_TYPE_OCR,
    CHECK_TYPE_PRODUCT,
    DOUBTFUL,
    HALAL,
    HARAM,
    UNKNOWN,
    BOYCOTT_NONE,
    BOYCOTT_ACTIVE,
    BOYCOTT_REVIEW,
)
SEPARATORS_RE = re.compile(r"[,;\n]+")
INGREDIENTS_HEADER_RE = re.compile(r"ingredients?\s*[:\-]\s*", re.IGNORECASE)
OCR_NOISE_RE = re.compile(r"[^a-zA-Z0-9,\-;:()%/\n ]+")
OCR_COMMON_FIXES = {
    "e 120": "e120",
    "e-120": "e120",
    "e 471": "e471",
    "e-471": "e471",
    "carrnine": "carmine",
    "gelatine": "gelatin",
    "flavourings": "flavors",
}
FAVORITE_LIMIT = 100
HISTORY_LIMIT = 200
CYRILLIC_TO_LATIN_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}
QUERY_ALIASES = {
    "cococola": "coca cola",
    "cocacola": "coca cola",
    "coco cola": "coca cola",
    "coca-cola": "coca cola",
    "cocacolazero": "coca cola zero",
    "coca cola zero": "coca cola zero",
    "nestle": "nestle",
    "kinderbueno": "kinder bueno",
    "kinder bueno": "kinder bueno",
    "нестле": "nestle",
    "нестлэ": "nestle",
    "киндер буэно": "kinder bueno",
    "киндер": "kinder",
    "кока кола": "coca cola",
    "кокакола": "coca cola",
    "кока-кола": "coca cola",
    "кока кола зеро": "coca cola zero",
    "кока кола ваниль": "coca cola vanilla",
    "пепси": "pepsi",
    "пепси кола": "pepsi",
    "пепси-кола": "pepsi",
    "сникерс": "snickers",
    "марс": "mars",
    "баунти": "bounty",
    "твикс": "twix",
    "милка": "milka",
    "нутелла": "nutella",
    "ферреро роше": "ferrero rocher",
    "киткат": "kitkat",
    "кит кат": "kitkat",
    "желатин": "gelatin",
    "кармин": "carmine",
    "лецитин": "lecithin",
    "алкоголь": "alcohol",
    "свинина": "pork",
    "сало": "lard",
    "коллаген": "collagen",
    "зефир": "marshmallow",
}
OFFLINE_KNOWN_MATCHES = {
    "nestle": {
        "kind": "brand",
        "name": "Nestle",
        "provider": "Zeekr offline catalog",
        "summary": "Популярный международный бренд. Для точного халяльного статуса смотрите конкретный товар и региональный сертификат.",
        "boycott_status": BOYCOTT_NONE,
    },
    "coca cola": {
        "kind": "product",
        "name": "Coca-Cola",
        "brand_name": "The Coca-Cola Company",
        "provider": "Zeekr offline catalog",
        "category": "beverages",
        "full_ingredients_text": "water, sugar, carbon dioxide, caramel color, phosphoric acid, natural flavors, caffeine",
        "status": DOUBTFUL,
        "confidence": "74.00",
        "reason": "Типичный состав Coca-Cola обычно не содержит явных харам-компонентов, но натуральные ароматизаторы без официального сертификата лучше считать сомнительными.",
    },
    "coca cola zero": {
        "kind": "product",
        "name": "Coca-Cola Zero",
        "brand_name": "The Coca-Cola Company",
        "provider": "Zeekr offline catalog",
        "category": "beverages",
        "full_ingredients_text": "carbonated water, caramel color, phosphoric acid, aspartame, acesulfame potassium, natural flavors, caffeine",
        "status": DOUBTFUL,
        "confidence": "72.00",
        "reason": "Точный состав зависит от страны. Без официального сертификата ароматизаторы лучше считать сомнительными.",
    },
    "pepsi": {
        "kind": "product",
        "name": "Pepsi",
        "brand_name": "PepsiCo",
        "provider": "Zeekr offline catalog",
        "category": "beverages",
        "full_ingredients_text": "carbonated water, sugar, caramel color, phosphoric acid, caffeine, natural flavors",
        "status": DOUBTFUL,
        "confidence": "72.00",
        "reason": "По типичному составу явных харам-компонентов нет, но натуральные ароматизаторы без сертификата лучше считать сомнительными.",
    },
    "kinder bueno": {
        "kind": "product",
        "name": "Kinder Bueno",
        "brand_name": "Ferrero",
        "provider": "Zeekr offline catalog",
        "category": "sweets",
        "full_ingredients_text": "milk chocolate, sugar, wheat flour, palm oil, hazelnuts, skimmed milk powder, cocoa, emulsifiers, flavors",
        "status": DOUBTFUL,
        "confidence": "70.00",
        "reason": "Сладости такого типа часто содержат ароматизаторы и эмульгаторы, происхождение которых без официального источника лучше считать сомнительным.",
    },
}


@dataclass
class IngredientDecision:
    raw_name: str
    normalized_name: str
    ingredient: Ingredient | None
    status: str
    reason: str
    confidence_score: Decimal
    matched_by: str = "unknown"


@dataclass
class OfficialRegistryMatch:
    kind: str
    provider: str
    name: str
    company_name: str = ""
    certificate_number: str = ""
    valid_until: str = ""
    source_url: str = ""
    summary: str = ""


def transliterate_cyrillic_to_latin(value):
    return "".join(CYRILLIC_TO_LATIN_MAP.get(char, char) for char in value.lower())


def build_query_variants(query):
    query = re.sub(r"\s+", " ", (query or "").strip())
    if not query:
        return []

    variants = []

    def add_variant(value):
        normalized = re.sub(r"\s+", " ", (value or "").strip())
        if normalized and normalized not in variants:
            variants.append(normalized)

    add_variant(query)
    lowered = query.lower()
    add_variant(lowered)
    if lowered in QUERY_ALIASES:
        add_variant(QUERY_ALIASES[lowered])
    transliterated = transliterate_cyrillic_to_latin(query)
    add_variant(transliterated)
    if transliterated in QUERY_ALIASES:
        add_variant(QUERY_ALIASES[transliterated])
    simplified = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ\s]+", " ", query).lower()
    add_variant(simplified)
    if simplified in QUERY_ALIASES:
        add_variant(QUERY_ALIASES[simplified])
    simplified_transliterated = transliterate_cyrillic_to_latin(simplified)
    add_variant(simplified_transliterated)
    if simplified_transliterated in QUERY_ALIASES:
        add_variant(QUERY_ALIASES[simplified_transliterated])
    return variants


class CuratedCatalogService:
    provider_name = "Zeekr offline catalog"

    def search(self, query_variants):
        for variant in query_variants:
            key = variant.lower().strip()
            if key in OFFLINE_KNOWN_MATCHES:
                return OFFLINE_KNOWN_MATCHES[key]
        return None

    def sync_match(self, payload):
        if not payload:
            return None, None

        if payload["kind"] == "brand":
            brand, _ = Brand.objects.get_or_create(
                name=payload["name"],
                defaults={
                    "description": payload.get("summary", ""),
                    "source_name": payload.get("provider", self.provider_name),
                    "boycott_status": payload.get("boycott_status", BOYCOTT_NONE),
                },
            )
            brand.description = payload.get("summary", brand.description)
            brand.source_name = payload.get("provider", self.provider_name)
            brand.boycott_status = payload.get("boycott_status", brand.boycott_status)
            brand.save(update_fields=["description", "source_name", "boycott_status", "updated_at"])
            return None, brand

        brand = None
        brand_name = payload.get("brand_name")
        if brand_name:
            brand, _ = Brand.objects.get_or_create(
                name=brand_name,
                defaults={
                    "description": f"Бренд из локального офлайн-каталога {self.provider_name}.",
                    "source_name": self.provider_name,
                },
            )

        product, _ = Product.objects.get_or_create(
            name=payload["name"],
            brand=brand,
            defaults={
                "category": payload.get("category", "other"),
                "full_ingredients_text": payload.get("full_ingredients_text", ""),
                "halal_status": payload.get("status", UNKNOWN),
                "status_reason": payload.get("reason", ""),
                "confidence_score": Decimal(str(payload.get("confidence", "65.00"))),
                "source_name": payload.get("provider", self.provider_name),
            },
        )
        product.category = payload.get("category", product.category)
        product.full_ingredients_text = payload.get("full_ingredients_text", product.full_ingredients_text)
        product.halal_status = payload.get("status", product.halal_status)
        product.status_reason = payload.get("reason", product.status_reason)
        product.confidence_score = Decimal(str(payload.get("confidence", product.confidence_score)))
        product.source_name = payload.get("provider", self.provider_name)
        product.save(
            update_fields=[
                "category",
                "full_ingredients_text",
                "halal_status",
                "status_reason",
                "confidence_score",
                "source_name",
                "updated_at",
            ]
        )
        return product, brand


class IngredientAnalyzer:
    HEURISTIC_RULES = {
        "gelatin": (HARAM, "Gelatin is treated as haram unless halal origin is confirmed.", Decimal("98.00")),
        "e120": (HARAM, "E120 (carmine) is commonly derived from insects.", Decimal("99.00")),
        "carmine": (HARAM, "Carmine is commonly derived from insects.", Decimal("99.00")),
        "alcohol": (HARAM, "Alcohol is prohibited.", Decimal("99.00")),
        "natural flavors": (DOUBTFUL, "Natural flavors may hide animal or alcohol-based carriers.", Decimal("82.00")),
        "enzymes": (DOUBTFUL, "Enzyme origin is often unclear without manufacturer data.", Decimal("80.00")),
        "e471": (DOUBTFUL, "E471 can be plant-based or animal-based depending on source.", Decimal("85.00")),
        "lecithin": (DOUBTFUL, "Lecithin can be soy, sunflower, or animal-derived.", Decimal("72.00")),
        "pork": (HARAM, "Pork is prohibited.", Decimal("99.00")),
        "lard": (HARAM, "Lard is prohibited.", Decimal("99.00")),
    }

    def normalize_name(self, value):
        cleaned = value.strip().lower()
        cleaned = OCR_NOISE_RE.sub(" ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-")
        for source, target in OCR_COMMON_FIXES.items():
            cleaned = cleaned.replace(source, target)
        return cleaned

    def split_ingredients(self, text):
        without_header = INGREDIENTS_HEADER_RE.sub("", text or "").strip()
        chunks = [part.strip(" .") for part in SEPARATORS_RE.split(without_header)]
        cleaned = []
        seen = set()
        for chunk in chunks:
            normalized = self.normalize_name(chunk)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            cleaned.append(chunk)
        return cleaned

    def find_reference(self, normalized_name):
        exact = Ingredient.objects.filter(name__iexact=normalized_name).first()
        if exact:
            return exact, "exact_name"

        alias = Ingredient.objects.filter(aliases__icontains=normalized_name).first()
        if alias:
            return alias, "alias"

        partial = Ingredient.objects.filter(
            Q(name__icontains=normalized_name) | Q(aliases__icontains=normalized_name)
        ).first()
        if partial:
            return partial, "partial"

        return None, "none"

    def analyze_name(self, raw_name):
        normalized_name = self.normalize_name(raw_name)
        ingredient, matched_by = self.find_reference(normalized_name)
        if ingredient:
            confidence = ingredient.confidence_score
            if matched_by == "partial":
                confidence = min(confidence, Decimal("78.00"))
            return IngredientDecision(
                raw_name=raw_name,
                normalized_name=normalized_name,
                ingredient=ingredient,
                status=ingredient.status,
                reason=ingredient.reason or ingredient.description or "Taken from the internal ingredient reference.",
                confidence_score=confidence,
                matched_by=matched_by,
            )

        for key, rule in self.HEURISTIC_RULES.items():
            if key in normalized_name:
                status, reason, confidence_score = rule
                return IngredientDecision(raw_name, normalized_name, None, status, reason, confidence_score, "heuristic")

        return IngredientDecision(
            raw_name,
            normalized_name,
            None,
            UNKNOWN,
            "There is not enough data to classify this ingredient confidently.",
            Decimal("35.00"),
            "unknown",
        )

    def summarize(self, decisions):
        if not decisions:
            return UNKNOWN, "No ingredients were found in the provided data.", Decimal("0.00")

        statuses = [item.status for item in decisions]
        if HARAM in statuses:
            status = HARAM
        elif DOUBTFUL in statuses or UNKNOWN in statuses:
            status = DOUBTFUL
        else:
            status = HALAL

        haram_count = sum(1 for item in decisions if item.status == HARAM)
        doubtful_count = sum(1 for item in decisions if item.status == DOUBTFUL)
        unknown_count = sum(1 for item in decisions if item.status == UNKNOWN)
        average_confidence = sum((item.confidence_score for item in decisions), Decimal("0.00")) / max(len(decisions), 1)

        if status == HARAM:
            confidence = min(Decimal("99.00"), average_confidence + Decimal("10.00") + haram_count)
        elif status == DOUBTFUL:
            confidence = max(Decimal("62.00"), average_confidence - Decimal("6.00") + doubtful_count)
        else:
            confidence = max(Decimal("78.00"), average_confidence - Decimal("2.00"))
        confidence = max(Decimal("35.00"), min(Decimal("99.00"), confidence - unknown_count))

        reasons = [f"{item.raw_name}: {item.reason}" for item in decisions[:6]]
        summary = (
            f"Detected {len(decisions)} ingredients. "
            f"Haram: {haram_count}, doubtful: {doubtful_count}, unknown: {unknown_count}. "
            + " ".join(reasons)
        )
        return status, summary, confidence

    def analyze_many(self, raw_names):
        return [self.analyze_name(name) for name in raw_names]


class OCRService:
    def _prepare_variants(self, image_field):
        image_field.open("rb")
        raw_bytes = image_field.read()
        image_field.seek(0)
        base_image = Image.open(BytesIO(raw_bytes)).convert("RGB")
        grayscale = ImageOps.grayscale(base_image)
        contrasted = ImageEnhance.Contrast(grayscale).enhance(2.0)
        sharpened = contrasted.filter(ImageFilter.SHARPEN)
        thresholded = sharpened.point(lambda x: 255 if x > 160 else 0)
        enlarged = sharpened.resize((sharpened.width * 2, sharpened.height * 2))
        return [base_image, grayscale, sharpened, thresholded, enlarged]

    def _score_text(self, text):
        if not text:
            return 0
        cleaned = OCR_NOISE_RE.sub(" ", text)
        words = [part for part in re.split(r"[\s,;]+", cleaned) if len(part) > 1]
        return len(words)

    def extract_text(self, image_field):
        tesseract_cmd = getattr(settings, "TESSERACT_CMD", "")
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        try:
            best_text = ""
            best_score = -1
            for image in self._prepare_variants(image_field):
                for config in ("--psm 6", "--psm 11", "--psm 4"):
                    text = pytesseract.image_to_string(image, config=config)
                    score = self._score_text(text)
                    if score > best_score:
                        best_score = score
                        best_text = text
            return self.clean_text(best_text)
        except TesseractNotFoundError:
            return ""

    def clean_text(self, text):
        cleaned = (text or "").replace("\r", "\n")
        for source, target in OCR_COMMON_FIXES.items():
            cleaned = re.sub(re.escape(source), target, cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\n{2,}", "\n", cleaned)
        return cleaned.strip()


class AIExplanationService:
    def __init__(self):
        self.last_error = ""

    def _client(self):
        self.last_error = ""
        api_key = getattr(settings, "OPENAI_API_KEY", "")
        if not api_key:
            self.last_error = "OPENAI_API_KEY не задан."
            return None
        return OpenAI(api_key=api_key)

    def build_local_analysis(self, decisions, final_status):
        verdict = {
            "status": final_status,
            "label": final_status.title(),
            "summary": "No ingredients were recognized." if not decisions else "",
        }
        if not decisions:
            return {
                "verdict": verdict,
                "risky_ingredients": [],
                "uncertain_ingredients": [],
                "safe_ingredients": [],
                "ingredient_breakdown": [],
                "next_action": "Upload a clearer ingredients photo or enter ingredients manually.",
                "sources": ["local_heuristics"],
            }

        haram = [item for item in decisions if item.status == HARAM]
        doubtful = [item for item in decisions if item.status == DOUBTFUL]
        unknown = [item for item in decisions if item.status == UNKNOWN]
        halal = [item for item in decisions if item.status == HALAL]
        verdict["summary"] = self.build_local_summary(decisions, final_status)
        return {
            "verdict": verdict,
            "risky_ingredients": [self._decision_payload(item) for item in haram],
            "uncertain_ingredients": [self._decision_payload(item) for item in doubtful + unknown],
            "safe_ingredients": [self._decision_payload(item) for item in halal],
            "ingredient_breakdown": [self._decision_payload(item) for item in decisions],
            "next_action": self._build_next_action(final_status, haram, doubtful, unknown),
            "sources": ["local_heuristics", "internal_reference"],
        }

    def build_local_summary(self, decisions, final_status):
        if not decisions:
            return "No ingredients were recognized."
        lines = [f"Final status: {final_status.title()}."]
        haram = [item.raw_name for item in decisions if item.status == HARAM]
        doubtful = [item.raw_name for item in decisions if item.status == DOUBTFUL]
        unknown = [item.raw_name for item in decisions if item.status == UNKNOWN]
        if haram:
            lines.append(f"Critical ingredients: {', '.join(haram[:4])}.")
        if doubtful:
            lines.append(f"Need clarification: {', '.join(doubtful[:4])}.")
        if unknown:
            lines.append(f"Missing enough data for: {', '.join(unknown[:4])}.")
        lines.extend(f"{item.raw_name}: {item.status.title()} because {item.reason}" for item in decisions[:4])
        return " ".join(lines)

    def build_openai_analysis(self, decisions, final_status):
        client = self._client()
        if not client:
            return self.build_local_analysis(decisions, final_status)

        compact = [
            {
                "name": item.raw_name,
                "status": item.status,
                "reason": item.reason,
                "confidence": str(item.confidence_score),
            }
            for item in decisions[:10]
        ]
        try:
            response = client.responses.create(
                model=getattr(settings, "OPENAI_MODEL", "gpt-4.1-mini"),
                text={"format": {"type": "json_object"}},
                input=(
                    "You are a halal product analyst. "
                    f"Final product status: {final_status}. "
                    f"Ingredient decisions: {compact}. "
                    "Return valid JSON with keys verdict, risky_ingredients, uncertain_ingredients, "
                    "safe_ingredients, ingredient_breakdown, next_action, sources. "
                    "Be precise and avoid generic filler."
                ),
            )
            output = response.output_text
            if isinstance(output, str):
                import json

                parsed = json.loads(output)
            else:
                parsed = output
            parsed.setdefault("verdict", {})
            parsed["verdict"].setdefault("status", final_status)
            parsed["verdict"].setdefault("label", final_status.title())
            parsed["verdict"].setdefault("summary", self.build_local_summary(decisions, final_status))
            parsed.setdefault("sources", ["openai", "local_heuristics", "internal_reference"])
            return parsed
        except OpenAIError:
            return self.build_local_analysis(decisions, final_status)
        except Exception:
            return self.build_local_analysis(decisions, final_status)

    def build_openai_photo_analysis(self, *, image_field, title="", country="", raw_text=""):
        client = self._client()
        if not client:
            return None

        image_field.open("rb")
        image_bytes = image_field.read()
        image_field.seek(0)
        image_data_url = f"data:image/png;base64,{base64.b64encode(image_bytes).decode('ascii')}"
        prompt = (
            "You are a halal product analyst. "
            "Analyze the product from the photo and optional product title. "
            "Extract ingredients from the label if visible. If the label is unreadable, use the title and visible cues "
            "to give a cautious verdict. Return valid JSON with keys: product_name, extracted_text, final_status, "
            "final_reason, confidence_score, ai_summary, ingredients. "
            "ingredients must be an array of objects with keys name, normalized_name, status, reason, confidence, matched_by. "
            "Use statuses only from: halal, haram, doubtful, unknown. "
            f"Known product title: {title or 'not provided'}. "
            f"Country: {country or 'not provided'}. "
            f"Local OCR text: {raw_text or 'empty'}."
        )
        try:
            response = client.responses.create(
                model=getattr(settings, "OPENAI_MODEL", "gpt-4.1-mini"),
                text={"format": {"type": "json_object"}},
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": prompt},
                            {"type": "input_image", "image_url": image_data_url},
                        ],
                    }
                ],
            )
            output = response.output_text
            return json.loads(output) if isinstance(output, str) else output
        except Exception as exc:
            self.last_error = f"Ошибка OpenAI photo analysis: {exc}"
            return None

    def build_openai_name_analysis(self, *, query, country=""):
        client = self._client()
        if not client or not query:
            return None

        prompt = (
            "You are a halal product analyst. "
            "The user only knows the product name and maybe country. "
            "Return a cautious JSON analysis with keys: product_name, brand_name, category, country, "
            "likely_ingredients_text, final_status, final_reason, confidence_score, ai_summary, ingredients. "
            "ingredients must be an array of objects with keys name, normalized_name, status, reason, confidence, matched_by. "
            "Use statuses only from: halal, haram, doubtful, unknown. "
            "If exact composition is unknown, return a cautious doubtful verdict and explain that it is based on name-level inference. "
            f"Product query: {query}. Country: {country or 'not provided'}."
        )
        try:
            response = client.responses.create(
                model=getattr(settings, "OPENAI_MODEL", "gpt-4.1-mini"),
                text={"format": {"type": "json_object"}},
                input=prompt,
            )
            output = response.output_text
            return json.loads(output) if isinstance(output, str) else output
        except Exception as exc:
            self.last_error = f"Ошибка OpenAI name analysis: {exc}"
            return None

    def _decision_payload(self, item):
        return {
            "name": item.raw_name,
            "normalized_name": item.normalized_name,
            "status": item.status,
            "reason": item.reason,
            "confidence": str(item.confidence_score),
            "matched_by": item.matched_by,
        }

    def _build_next_action(self, final_status, haram, doubtful, unknown):
        if final_status == HARAM and haram:
            return "Avoid this product unless the manufacturer provides a corrected ingredient list."
        if doubtful or unknown:
            return "Ask the manufacturer for the source of doubtful ingredients or upload a sharper label photo."
        return "No obvious red flags found in the listed ingredients."


class ProductAnalyzerService:
    def __init__(self):
        self.ingredient_analyzer = IngredientAnalyzer()
        self.ocr_service = OCRService()
        self.ai_service = AIExplanationService()

    def analyze_product(self, product):
        decisions = self.analyze_text(product.full_ingredients_text)
        status, reason, confidence = self.ingredient_analyzer.summarize(decisions)
        product.halal_status = status
        product.status_reason = reason
        product.confidence_score = confidence
        product.save(update_fields=["halal_status", "status_reason", "confidence_score", "updated_at"])
        self._sync_product_ingredients(product, decisions)
        return product, decisions

    @transaction.atomic
    def analyze_product_name_with_ai(self, query, country=""):
        payload = self.ai_service.build_openai_name_analysis(query=query, country=country)
        if not payload:
            return None, [], self.ai_service.last_error or "OpenAI не вернул результат."

        product_name = (payload.get("product_name") or query).strip()
        brand_name = (payload.get("brand_name") or "").strip()
        brand = None
        if brand_name:
            brand, _ = Brand.objects.get_or_create(name=brand_name)

        product, _created = Product.objects.get_or_create(
            name=product_name,
            brand=brand,
            defaults={
                "country": payload.get("country") or country,
                "category": payload.get("category") or "other",
                "full_ingredients_text": payload.get("likely_ingredients_text") or "",
                "source_name": "OpenAI name analysis",
            },
        )
        product.country = payload.get("country") or product.country or country
        product.category = payload.get("category") or product.category or "other"
        product.full_ingredients_text = payload.get("likely_ingredients_text") or product.full_ingredients_text
        product.halal_status = payload.get("final_status") or UNKNOWN
        product.status_reason = payload.get("final_reason") or "AI analysis based on product name."
        product.confidence_score = self._decimal_confidence(payload.get("confidence_score"), Decimal("55.00"))
        product.source_name = "OpenAI name analysis"
        product.save()

        decisions = self._decisions_from_ai_payload(payload.get("ingredients") or [])
        if decisions:
            self._sync_product_ingredients(product, decisions)
        return product, decisions, ""

    def analyze_text(self, text):
        names = self.ingredient_analyzer.split_ingredients(text)
        return [self.ingredient_analyzer.analyze_name(name) for name in names]

    @transaction.atomic
    def analyze_ocr_request(self, request_obj):
        raw_text = self.ocr_service.extract_text(request_obj.image)
        decisions = self.analyze_text(raw_text)
        ai_photo_analysis = None
        if not decisions or all(item.status == UNKNOWN for item in decisions):
            ai_photo_analysis = self.ai_service.build_openai_photo_analysis(
                image_field=request_obj.image,
                title=request_obj.title,
                country=request_obj.country,
                raw_text=raw_text,
            )
            if ai_photo_analysis:
                raw_text = ai_photo_analysis.get("extracted_text") or raw_text
                decisions = self._decisions_from_ai_payload(ai_photo_analysis.get("ingredients") or [])

        final_status, final_reason, confidence = self.ingredient_analyzer.summarize(decisions)
        if ai_photo_analysis:
            final_status = ai_photo_analysis.get("final_status", final_status) or final_status
            final_reason = ai_photo_analysis.get("final_reason", final_reason) or final_reason
            confidence = self._decimal_confidence(ai_photo_analysis.get("confidence_score"), confidence)
            ai_analysis = self._normalize_ai_payload(ai_photo_analysis, decisions, final_status)
        else:
            ai_analysis = self.ai_service.build_openai_analysis(decisions, final_status)
        request_obj.raw_ocr_text = raw_text
        request_obj.cleaned_ingredients_text = ", ".join(item.normalized_name for item in decisions)
        request_obj.final_status = final_status
        request_obj.final_reason = final_reason
        request_obj.confidence_score = confidence
        request_obj.ai_analysis_json = ai_analysis
        request_obj.ai_summary = ai_analysis.get("verdict", {}).get("summary", self.ai_service.build_local_summary(decisions, final_status))
        request_obj.save()

        request_obj.ingredient_results.all().delete()
        for item in decisions:
            OCRIngredientResult.objects.create(
                request=request_obj,
                ingredient=item.ingredient,
                raw_name=item.raw_name,
                normalized_name=item.normalized_name,
                status=item.status,
                reason=item.reason,
                confidence_score=item.confidence_score,
            )
        return request_obj, decisions

    def _decisions_from_ai_payload(self, ingredients):
        decisions = []
        for item in ingredients:
            raw_name = (item.get("name") or "").strip()
            normalized_name = (item.get("normalized_name") or self.ingredient_analyzer.normalize_name(raw_name)).strip()
            if not raw_name:
                continue
            ingredient, matched_by = self.ingredient_analyzer.find_reference(normalized_name)
            decisions.append(
                IngredientDecision(
                    raw_name=raw_name,
                    normalized_name=normalized_name,
                    ingredient=ingredient,
                    status=item.get("status") or UNKNOWN,
                    reason=item.get("reason") or "AI-based product analysis.",
                    confidence_score=self._decimal_confidence(item.get("confidence"), Decimal("65.00")),
                    matched_by=item.get("matched_by") or matched_by or "ai_vision",
                )
            )
        return decisions

    def _normalize_ai_payload(self, payload, decisions, final_status):
        summary = payload.get("ai_summary") or self.ai_service.build_local_summary(decisions, final_status)
        return {
            "verdict": {
                "status": payload.get("final_status") or final_status,
                "label": (payload.get("final_status") or final_status).title(),
                "summary": summary,
            },
            "ingredient_breakdown": [self.ai_service._decision_payload(item) for item in decisions],
            "risky_ingredients": [self.ai_service._decision_payload(item) for item in decisions if item.status == HARAM],
            "uncertain_ingredients": [self.ai_service._decision_payload(item) for item in decisions if item.status in {DOUBTFUL, UNKNOWN}],
            "safe_ingredients": [self.ai_service._decision_payload(item) for item in decisions if item.status == HALAL],
            "next_action": payload.get("final_reason") or self.ai_service._build_next_action(
                final_status,
                [item for item in decisions if item.status == HARAM],
                [item for item in decisions if item.status == DOUBTFUL],
                [item for item in decisions if item.status == UNKNOWN],
            ),
            "sources": ["openai_vision", "product_title", "local_heuristics"],
            "product_name": payload.get("product_name") or "",
            "extracted_text": payload.get("extracted_text") or "",
        }

    def _decimal_confidence(self, value, default):
        if value in (None, ""):
            return default
        try:
            return Decimal(str(value))
        except Exception:
            return default

    def find_alternatives(self, product, limit=4):
        explicit = ProductAlternative.objects.filter(source_product=product).select_related("alternative_product")[:limit]
        alternatives = [row.alternative_product for row in explicit]
        if len(alternatives) >= limit:
            return alternatives
        fallback = (
            Product.objects.filter(category=product.category, halal_status=HALAL)
            .exclude(pk=product.pk)
            .select_related("brand")[: limit - len(alternatives)]
        )
        return alternatives + list(fallback)

    def _sync_product_ingredients(self, product, decisions):
        product.product_ingredients.all().delete()
        for index, item in enumerate(decisions, start=1):
            ingredient = item.ingredient
            if ingredient is None:
                ingredient, _ = Ingredient.objects.get_or_create(
                    name=item.normalized_name.title(),
                    defaults={
                        "status": item.status,
                        "reason": item.reason,
                        "confidence_score": item.confidence_score,
                    },
                )
            ProductIngredient.objects.create(
                product=product,
                ingredient=ingredient,
                raw_name=item.raw_name,
                position=index,
                status_at_analysis=item.status,
                notes=item.reason,
            )


class ExternalCatalogService:
    search_url = "https://world.openfoodfacts.org/cgi/search.pl"
    freshness_hours = 24
    provider_name = "OpenFoodFacts"
    cache_timeout_seconds = 15 * 60
    request_timeout_seconds = 2.5

    def __init__(self):
        self.analyzer = ProductAnalyzerService()
        self.last_error = ""

    def _cache_get(self, key, default=None):
        try:
            return cache.get(key, default)
        except RedisError:
            return default
        except Exception:
            return default

    def _cache_set(self, key, value, timeout=None):
        try:
            cache.set(key, value, timeout if timeout is not None else self.cache_timeout_seconds)
        except RedisError:
            return
        except Exception:
            return

    def is_fresh(self, cache_row):
        if not cache_row:
            return False
        age = timezone.now() - cache_row.last_synced_at
        return age.total_seconds() < self.freshness_hours * 3600

    def search_and_cache_product(self, query):
        self.last_error = ""
        if not query:
            return None
        normalized_query = query.strip().lower()
        cache_key = f"external_product:{self.provider_name}:{normalized_query}"
        cached_product_id = self._cache_get(cache_key)
        if cached_product_id == "miss":
            return None
        if cached_product_id:
            cached_product = Product.objects.filter(pk=cached_product_id).select_related("brand").first()
            if cached_product:
                return cached_product

        existing_cache = ExternalProductCache.objects.filter(query__iexact=query).select_related("product").first()
        if existing_cache and existing_cache.product and self.is_fresh(existing_cache):
            self._cache_set(cache_key, existing_cache.product_id, self.cache_timeout_seconds)
            return existing_cache.product

        try:
            response = requests.get(
                self.search_url,
                params={
                    "search_terms": query,
                    "search_simple": 1,
                    "action": "process",
                    "json": 1,
                    "page_size": 1,
                },
                timeout=self.request_timeout_seconds,
            )
            response.raise_for_status()
        except requests.RequestException:
            self.last_error = "OpenFoodFacts недоступен или не ответил."
            self._cache_set(cache_key, "miss", self.cache_timeout_seconds)
            return None

        payload = response.json()
        products = payload.get("products") or []
        if not products:
            self.last_error = "OpenFoodFacts не нашел товар."
            self._cache_set(cache_key, "miss", self.cache_timeout_seconds)
            return None

        raw_product = products[0]
        external_id = str(raw_product.get("id") or raw_product.get("_id") or query)
        cached = ExternalProductCache.objects.filter(external_id=external_id).select_related("product").first()
        if cached and cached.product and self.is_fresh(cached):
            self._cache_set(cache_key, cached.product_id, self.cache_timeout_seconds)
            return cached.product

        brand_name = (raw_product.get("brands") or "").split(",")[0].strip()
        brand = None
        if brand_name:
            brand, _ = Brand.objects.get_or_create(name=brand_name)

        product, _ = Product.objects.get_or_create(
            name=raw_product.get("product_name") or query,
            brand=brand,
            defaults={
                "barcode": raw_product.get("code", ""),
                "country": raw_product.get("countries", ""),
                "full_ingredients_text": raw_product.get("ingredients_text", ""),
                "source_name": self.provider_name,
                "source_url": raw_product.get("url", ""),
            },
        )
        updated_fields = []
        if raw_product.get("ingredients_text"):
            product.full_ingredients_text = raw_product.get("ingredients_text", "")
            updated_fields.append("full_ingredients_text")
        if raw_product.get("code"):
            product.barcode = raw_product.get("code", "")
            updated_fields.append("barcode")
        if raw_product.get("countries"):
            product.country = raw_product.get("countries", "")
            updated_fields.append("country")
        product.source_name = self.provider_name
        product.source_url = raw_product.get("url", "")
        product.updated_from_source_at = timezone.now()
        updated_fields.extend(["source_name", "source_url", "updated_from_source_at", "updated_at"])
        if updated_fields:
            product.save(update_fields=list(dict.fromkeys(updated_fields)))

        ExternalProductCache.objects.update_or_create(
            external_id=external_id,
            defaults={
                "query": query,
                "provider": self.provider_name,
                "payload": raw_product,
                "normalized_name": product.name,
                "product": product,
            },
        )
        self._cache_set(cache_key, product.pk, self.cache_timeout_seconds)
        if product.full_ingredients_text:
            self.analyzer.analyze_product(product)
        return product

    def available_sources(self):
        return [self.provider_name]


class OfficialHalalSourcesService:
    ifanca_url = "https://ifanca.org/halal-certified-products/"
    mui_url = "https://halalmui.org/search-product-2/"
    cache_timeout_seconds = 60 * 60
    request_timeout_seconds = 2.5

    def __init__(self):
        self.last_error = ""
        self.last_provider = ""

    def search(self, query):
        self.last_error = ""
        self.last_provider = ""
        normalized_query = (query or "").strip()
        if not normalized_query:
            return None

        cache_key = f"official_halal_search:{normalized_query.lower()}"
        cached = self._cache_get(cache_key)
        if isinstance(cached, dict):
            self.last_provider = cached.get("provider", "")
            return OfficialRegistryMatch(**cached)
        if cached == "miss":
            self.last_error = "Официальные реестры не нашли совпадение."
            return None

        searchers = (self._search_ifanca, self._search_mui)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(searcher, normalized_query) for searcher in searchers]
            for future in as_completed(futures, timeout=self.request_timeout_seconds + 1):
                try:
                    match = future.result()
                except Exception:
                    match = None
                if match:
                    self.last_provider = match.provider
                    self._cache_set(cache_key, match.__dict__)
                    return match
        self._cache_set(cache_key, "miss")
        return None

    def sync_match(self, match):
        if not match:
            return None, None

        if match.kind == "brand":
            brand, _ = Brand.objects.get_or_create(
                name=match.name,
                defaults={
                    "description": match.summary,
                    "source_name": match.provider,
                },
            )
            updated = False
            if match.summary and brand.description != match.summary:
                brand.description = match.summary
                updated = True
            if match.provider and brand.source_name != match.provider:
                brand.source_name = match.provider
                updated = True
            if updated:
                brand.save(update_fields=["description", "source_name", "updated_at"])
            return None, brand

        brand = None
        if match.company_name:
            brand, _ = Brand.objects.get_or_create(
                name=match.company_name,
                defaults={
                    "description": f"Найдено в официальном халяльном реестре {match.provider}.",
                    "source_name": match.provider,
                },
            )
        product, _ = Product.objects.get_or_create(
            name=match.name,
            brand=brand,
            defaults={
                "halal_status": HALAL,
                "status_reason": match.summary or f"Найдено в официальном халяльном реестре {match.provider}.",
                "confidence_score": Decimal("97.00"),
                "source_name": match.provider,
                "source_url": match.source_url,
            },
        )
        product.halal_status = HALAL
        product.status_reason = match.summary or product.status_reason
        product.confidence_score = Decimal("97.00")
        product.source_name = match.provider
        product.source_url = match.source_url
        product.save(update_fields=["halal_status", "status_reason", "confidence_score", "source_name", "source_url", "updated_at"])
        return product, brand

    def _search_ifanca(self, query):
        try:
            response = requests.get(self.ifanca_url, params={"search": query}, timeout=self.request_timeout_seconds)
            response.raise_for_status()
        except requests.RequestException:
            self.last_error = "IFANCA недоступен или не ответил."
            return None

        lines = self._extract_text_lines(response.text)
        match_line = self._find_best_line(lines, query)
        if not match_line:
            return None

        kind = "brand"
        summary = "Найдено в реестре сертифицированных halal-продуктов IFANCA."
        if any(token in match_line.lower() for token in ("cookie", "chocolate", "drink", "milk", "bar", "wafer", "soup")):
            kind = "product"
        return OfficialRegistryMatch(
            kind=kind,
            provider="IFANCA",
            name=match_line,
            company_name=match_line if kind == "brand" else "",
            source_url=f"{self.ifanca_url}?search={requests.utils.quote(query)}",
            summary=summary,
        )

    def _search_mui(self, query):
        try:
            response = requests.get(self.mui_url, params={"s": query}, timeout=self.request_timeout_seconds)
            response.raise_for_status()
        except requests.RequestException:
            if not self.last_error:
                self.last_error = "MUI недоступен или не ответил."
            return None

        lines = self._extract_text_lines(response.text)
        match_index = self._find_best_line_index(lines, query)
        if match_index is None:
            return None

        name = lines[match_index]
        certificate = self._find_nearby(lines, match_index, lambda line: "lppom-" in line.lower())
        company_name = self._find_company_name(lines, match_index)
        valid_until = self._find_valid_until(lines, match_index)
        summary_parts = ["Найдено в официальном халяльном реестре MUI."]
        if certificate:
            summary_parts.append(f"Сертификат: {certificate}.")
        if valid_until:
            summary_parts.append(f"Действует до: {valid_until}.")
        return OfficialRegistryMatch(
            kind="product",
            provider="MUI",
            name=name,
            company_name=company_name,
            certificate_number=certificate,
            valid_until=valid_until,
            source_url=f"{self.mui_url}?s={requests.utils.quote(query)}",
            summary=" ".join(summary_parts),
        )

    def _cache_get(self, key, default=None):
        try:
            return cache.get(key, default)
        except Exception:
            return default

    def _cache_set(self, key, value, timeout=None):
        try:
            cache.set(key, value, timeout if timeout is not None else self.cache_timeout_seconds)
        except Exception:
            return

    def _extract_text_lines(self, html):
        text = re.sub(r"<script.*?>.*?</script>", " ", html, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<style.*?>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<[^>]+>", "\n", text)
        text = text.replace("&nbsp;", " ")
        lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
        return [line for line in lines if line]

    def _find_best_line(self, lines, query):
        index = self._find_best_line_index(lines, query)
        return lines[index] if index is not None else None

    def _find_best_line_index(self, lines, query):
        normalized_query = query.lower().strip()
        if not normalized_query:
            return None
        exact_candidates = [
            index for index, line in enumerate(lines)
            if normalized_query == line.lower().strip()
        ]
        if exact_candidates:
            return exact_candidates[0]
        contains_candidates = [
            index for index, line in enumerate(lines)
            if normalized_query in line.lower()
        ]
        return contains_candidates[0] if contains_candidates else None

    def _find_nearby(self, lines, index, predicate, radius=8):
        start = max(0, index - radius)
        end = min(len(lines), index + radius + 1)
        for line in lines[start:end]:
            if predicate(line):
                return line
        return ""

    def _find_company_name(self, lines, index):
        for offset in range(1, 8):
            if index + offset >= len(lines):
                break
            current = lines[index + offset]
            if current.lower() == "company name" and index + offset + 1 < len(lines):
                return lines[index + offset + 1]
        return ""

    def _find_valid_until(self, lines, index):
        for offset in range(1, 8):
            if index + offset >= len(lines):
                break
            current = lines[index + offset]
            if current.lower() == "valid end" and index + offset + 1 < len(lines):
                return lines[index + offset + 1]
        return ""


class UserActivityService:
    def record_history(self, *, user, check_type, query, result_status, product=None, ingredient=None, brand=None, ocr_request=None):
        recent_duplicate = SearchHistory.objects.filter(
            user=user,
            check_type=check_type,
            query__iexact=query,
            product=product,
            ingredient=ingredient,
            brand=brand,
            ocr_request=ocr_request,
            created_at__gte=timezone.now() - timezone.timedelta(minutes=10),
        ).first()
        if recent_duplicate:
            recent_duplicate.result_status = result_status
            recent_duplicate.save(update_fields=["result_status", "updated_at"])
            return recent_duplicate

        record = SearchHistory.objects.create(
            user=user,
            check_type=check_type,
            query=query,
            result_status=result_status,
            product=product,
            ingredient=ingredient,
            brand=brand,
            ocr_request=ocr_request,
        )
        stale_ids = list(
            SearchHistory.objects.filter(user=user).order_by("-created_at").values_list("id", flat=True)[HISTORY_LIMIT:]
        )
        if stale_ids:
            SearchHistory.objects.filter(id__in=stale_ids).delete()
        return record

    def toggle_favorite(self, *, user, content_type, target):
        lookup = {"user": user, content_type: target}
        favorite = FavoriteItem.objects.filter(**lookup).first()
        if favorite:
            favorite.delete()
            return False, None

        if FavoriteItem.objects.filter(user=user).count() >= FAVORITE_LIMIT:
            raise ValueError(f"Favorite limit reached ({FAVORITE_LIMIT}).")

        favorite = FavoriteItem.objects.create(**lookup)
        return True, favorite


class GPTOfficialWebCheckService:
    allowed_domains = ["halalmui.org", "halalrc.org", "ifanca.org"]

    def __init__(self):
        self.last_error = ""

    def _client(self):
        api_key = getattr(settings, "OPENAI_API_KEY", "")
        if not api_key:
            self.last_error = "OPENAI_API_KEY не задан."
            return None
        return OpenAI(api_key=api_key)

    def check(self, query, country=""):
        client = self._client()
        if not client:
            return None

        prompt = f"""
Проверь продукт/бренд: {query}
Страна: {country or "не указано"}

Ищи только на:
halalmui.org
halalrc.org
ifanca.org

Верни JSON:
product_name, brand_name, halal_status, boycott_status,
confidence_score, reason, sources.

halal_status только: halal, haram, doubtful, unknown.
boycott_status только: none, active, review, unknown.

Если нет официального совпадения — не выдумывай, ставь unknown/doubtful.
"""

        try:
            response = client.responses.create(
                model=getattr(settings, "OPENAI_MODEL", "gpt-4.1-mini"),
                tools=[
                    {
                        "type": "web_search",
                        "filters": {
                            "allowed_domains": self.allowed_domains
                        },
                    }
                ],
                tool_choice="required",
                include=["web_search_call.action.sources"],
                text={"format": {"type": "json_object"}},
                input=prompt,
            )
            return json.loads(response.output_text)
        except Exception as exc:
            self.last_error = str(exc)
            return None