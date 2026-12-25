"""Correspondance entre la taxonomie du dataset Shopify et les catégories SmartShop.

Le dataset fournit un champ ``ground_truth_category`` sous forme de chemin, par ex. :
    "Electronics > Audio > Audio Components > Headphones & Headsets > Headphones"

Chaque sous-catégorie SmartShop est définie par :
  * ``include``  : regex appliquée au chemin taxonomique ;
  * ``exclude``  : regex d'exclusion, appliquée UNIQUEMENT à la partie du chemin située
                   après le nœud reconnu par ``include`` ;
  * ``keywords`` : mots-clés attendus dans le titre/description (filtre anti-bruit
                   d'étiquetage) ;
  * ``price_range`` : fourchette de prix fictifs en MAD ;
  * ``extra``    : False = sous-catégorie « cœur » ; True = sous-catégorie « complément »,
                   utilisée seulement si les sous-catégories cœur de la catégorie ne
                   suffisent pas à atteindre le quota (voir ``prepare_dataset.py``).

Les expressions ci-dessous ont été vérifiées contre les chemins réels listés par
``python -m pipeline.audit_taxonomy`` (rapport du 25/11/2026).

ORDRE DE CORRESPONDANCE : les sous-catégories cœur sont testées avant les compléments ;
au sein d'un groupe, l'ordre de définition s'applique (le plus spécifique d'abord).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Category:
    slug: str
    name: str


CATEGORIES: tuple[Category, ...] = (
    Category("electronique", "Électronique"),
    Category("mode", "Mode"),
    Category("beaute", "Beauté"),
    Category("maison", "Maison"),
    Category("jouets", "Jouets"),
)
CATEGORY_BY_SLUG = {c.slug: c for c in CATEGORIES}


@lru_cache(maxsize=None)
def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


@dataclass(frozen=True)
class SubCategory:
    category: str
    slug: str
    name: str
    include: str
    price_range: tuple[int, int]
    keywords: str | None = None
    exclude: str | None = None
    extra: bool = False

    @property
    def key(self) -> str:
        return f"{self.category}/{self.slug}"

    def matches_path(self, path: str) -> bool:
        """Vrai si le chemin correspond à ``include`` (et pas à ``exclude`` en aval)."""
        m = _rx(self.include).search(path)
        if not m:
            return False
        return not (self.exclude and _rx(self.exclude).search(path[m.end():]))

    def matches_text(self, text: str) -> bool:
        return True if not self.keywords else bool(_rx(self.keywords).search(text))


def _s(category, slug, name, include, prices, keywords=None, exclude=None, extra=False):
    return SubCategory(category, slug, name, include, prices, keywords, exclude, extra)


SUBCATEGORIES: tuple[SubCategory, ...] = (
    # ======================= ÉLECTRONIQUE (cœur) =======================
    _s("electronique", "smartphones", "Smartphones",
       r"Telephony > Mobile (& Smart )?Phones", (1200, 12000),
       keywords=r"phone|galaxy|pixel|android|redmi|xiaomi|oneplus|huawei|oppo|realme|motorola|nokia|5g|mobile|t[ée]l[ée]phone",
       exclude=r"Accessor|Cases|Chargers"),
    _s("electronique", "ordinateurs", "Ordinateurs",
       r"Electronics > Computers > (Laptops|Desktop Computers|Notebooks)", (3500, 18000),
       keywords=r"laptop|notebook|macbook|chromebook|desktop|computer|\bpc\b|all-in-one|ordinateur|thinkpad|ideapad|inspiron|latitude|vivobook|zenbook|pavilion|imac|workstation|mini",
       exclude=r"Accessor|Parts"),
    _s("electronique", "tablettes", "Tablettes",
       r"Electronics > Computers > Tablet Computers", (800, 9000),
       keywords=r"tablet|ipad|galaxy tab|kindle|fire|tab\b|tablette", exclude=r"Accessor|Case|Cover"),
    _s("electronique", "cameras", "Caméras et appareils photo",
       r"Cameras & Optics > Cameras( >|$)", (800, 15000),
       keywords=r"camera|cam[ée]ra|dslr|mirrorless|camcorder|gopro|canon|nikon|sony|fujifilm|instax|polaroid|lumix|\beos\b|webcam|cctv|dash ?cam|photo|film|360|rangefinder|leica|olympus|pentax|kodak|insta",
       exclude=r"Accessor|Lens|Mount|Tripod|Bag|Case"),
    _s("electronique", "casques-audio", "Casques et écouteurs",
       r"Headphones & Headsets", (150, 3500),
       keywords=r"headphone|headset|earphone|earbud|airpods|casque|[ée]couteur|bluetooth|over-ear|on-ear|in-ear|noise|wireless|bone|conduction|ear",
       exclude=r"Accessor|Cushion|Pad|Replacement|Cable|Adapter|Stand|Amplifier"),
    _s("electronique", "enceintes", "Enceintes",
       r"Audio Components > Speakers", (100, 4000),
       keywords=r"speaker|enceinte|soundbar|subwoofer|bluetooth|woofer|audio|sound",
       exclude=r"Accessor|Parts|Mounts|Stands|Cables"),
    _s("electronique", "consoles", "Consoles de jeu",
       r"Electronics > Video Game Consoles( >|$)", (1500, 6000),
       keywords=r"console|playstation|ps[45]|xbox|nintendo|switch|retro|gaming"),
    # ----------------------- ÉLECTRONIQUE (compléments) ----------------
    _s("electronique", "composants-informatiques", "Composants informatiques",
       r"Electronics Accessories > Computer Components", (150, 4500),
       keywords=r"ram|memory|ssd|gpu|graphics|processor|cpu|motherboard|card|fan|cool|drive|hdd|power supply|psu|case|keyboard|mouse|usb|cable|adapter|\bpc\b|computer|laptop|storage|ddr|nvme|raid|controller|hub|dock|monitor|screen|board",
       extra=True),
    _s("electronique", "accessoires-photo", "Accessoires photo et optique",
       r"Camera & Optic Accessories > Camera Parts & Accessories", (100, 5000),
       keywords=r"lens|camera|tripod|filter|flash|strap|bag|battery|charger|mount|gimbal|lcd|viewfinder|cap\b|hood|adapter|ring|grip|photo|remote|shutter",
       extra=True),
    _s("electronique", "accessoires-audio", "Accessoires audio",
       r"Electronics > Audio > Audio Accessories", (50, 1500),
       keywords=r"audio|cable|adapter|amplifier|dac|mic|microphone|headphone|speaker|stand|mount|earbud|ear|case|jack|aux|sound|bluetooth|receiver|mixer|player|radio|turntable|vinyl|tape|cassette",
       extra=True),

    # ============================ MODE (cœur) ========================
    _s("mode", "chaussures", "Chaussures",
       r"Apparel & Accessories > Shoes( >|$)", (150, 1500),
       keywords=r"shoe|sneaker|boot|sandal|loafer|trainer|heel|pump|slipper|flip ?flop|clog|oxford|moccasin|chaussure|basket|mule|espadrille|runner|footwear|cleat|walker|slip-on|athletic",
       exclude=r"Care|Laces|Insoles|Polish"),
    _s("mode", "sacs", "Sacs",
       r"Handbags, Wallets & Cases > Handbags|Luggage & Bags > (Backpacks|Duffel Bags|Messenger Bags|Shopping Totes)", (120, 2500),
       keywords=r"bag|handbag|backpack|tote|purse|satchel|clutch|rucksack|duffel|messenger|crossbody|\bsac\b|cartable|pouch|hobo|bucket|shoulder",
       exclude=r"Charms|Organizers|Liners"),
    _s("mode", "vetements", "Vêtements",
       r"Apparel & Accessories > Clothing > (Dresses|Shirts & Tops|Pants|Outerwear|Skirts|Shorts|Suits|Activewear|Sweaters)", (80, 1200),
       keywords=r"shirt|tee\b|dress|pants|trouser|jeans|jacket|coat|hoodie|sweater|skirt|shorts|blouse|\btop\b|cardigan|jumpsuit|legging|blazer|suit|polo|vest|parka|pullover|robe|veste|pantalon|jupe|chemise|sweat|jogger|cargo|tank|chino|tights|fit|wear",
       exclude=r"Maternity|Baby|Toddler|Costume|Uniform"),
    _s("mode", "montres", "Montres",
       r"Jewelry > Watches", (150, 6000),
       keywords=r"watch|montre|chronograph|smartwatch|wristwatch|quartz|automatic|timepiece",
       exclude=r"Accessor|Parts|Straps|Bands"),
    _s("mode", "chapeaux", "Chapeaux et casquettes",
       r"Clothing Accessories > Hats", (60, 500),
       keywords=r"hat|cap\b|beanie|bonnet|casquette|fedora|beret|bucket|visor|snapback"),
    _s("mode", "lunettes", "Lunettes de soleil",
       r"Clothing Accessories > Sunglasses", (80, 2500),
       keywords=r"sunglass|glasses|lunettes|eyewear|shades|polarized|aviator"),
    _s("mode", "ceintures", "Ceintures",
       r"Clothing Accessories > Belts", (60, 800),
       keywords=r"belt|ceinture|buckle"),

    # ============================ BEAUTÉ (cœur) ======================
    _s("beaute", "parfums", "Parfums",
       r"Perfumes & Colognes", (150, 2500),
       keywords=r"perfume|parfum|cologne|eau de|fragrance|\bedp\b|\bedt\b|spray|mist|scent|attar|oud|toilette",
       exclude=r"Accessor|Bottle|Atomizer"),
    _s("beaute", "rouges-a-levres", "Rouges à lèvres et gloss",
       r"Makeup > Lip Makeup", (40, 500),
       keywords=r"lip|rouge|gloss|balm|liner|matte|tint|baume|l[èe]vres|stain|cheek",
       exclude=r"Applicator|Brush|Palette"),
    _s("beaute", "shampoings", "Shampoings et après-shampoings",
       r"Hair Care > Shampoo", (30, 400),
       keywords=r"shampoo|shampoing|conditioner|hair|cheveux|scalp|keratin|apr[èe]s|wash"),
    _s("beaute", "cremes", "Soins de la peau et crèmes",
       r"Cosmetics > Skin Care", (40, 800),
       keywords=r"cream|cr[èe]me|lotion|moisturi|serum|s[ée]rum|balm|butter|gel|spf|sunscreen|anti-?aging|hydrat|body|face|facial|skin|peau|mask|cleanser|toner|eye|essence|oil|wash|scrub|exfol"),
    _s("beaute", "vernis", "Vernis à ongles",
       r"Nail Care > Nail Polish", (20, 250),
       keywords=r"nail|polish|vernis|gel|manicure|lacquer"),
    _s("beaute", "maquillage-yeux", "Maquillage des yeux",
       r"Makeup > Eye Makeup", (40, 600),
       keywords=r"eye|mascara|eyeliner|eyeshadow|lash|brow|palette|kohl|khol", exclude=r"Brush"),
    _s("beaute", "bain-corps", "Bain et corps",
       r"Cosmetics > Bath & Body", (30, 500),
       keywords=r"soap|shower|bath|body|scrub|savon|gel|wash|bomb|salt|oil|lotion|butter"),
    # ----------------------- BEAUTÉ (compléments) ----------------------
    _s("beaute", "maquillage-visage", "Maquillage du visage",
       r"Cosmetics > Makeup", (40, 600),
       keywords=r"makeup|foundation|powder|blush|concealer|primer|bronzer|highlighter|brush|palette|setting|cosmetic|contour|compact|face|cheek|sponge|beauty",
       extra=True),
    _s("beaute", "soins-cheveux", "Soins et coiffage des cheveux",
       r"Personal Care > Hair Care", (40, 700),
       keywords=r"hair|cheveux|brush|comb|dryer|styling|gel|spray|wax|oil|colou?r|dye|serum|mask|treatment|curl|straight|wig|scalp",
       extra=True),

    # ============================ MAISON (cœur) ======================
    _s("maison", "chaises", "Chaises et fauteuils",
       r"Furniture > Chairs|Outdoor Seating > Outdoor Chairs", (250, 3500),
       keywords=r"chair|chaise|stool|seat|armchair|recliner|fauteuil|tabouret|rocker|rocking",
       exclude=r"Accessor|Replacement|Cover|Cushion|\bPads?\b|\bMats?\b|Parts"),
    _s("maison", "lampes", "Lampes et luminaires",
       r"Home & Garden > Lighting > (Lamps|Lighting Fixtures)", (80, 2500),
       keywords=r"lamp|lampe|light|lantern|chandelier|pendant|sconce|luminaire|\bled\b|lustre|applique|fixture",
       exclude=r"Accessor|Replacement|Parts|Shades?|Bulbs?|Covers?"),
    _s("maison", "canapes", "Canapés",
       r"Furniture > Sofas", (2500, 20000),
       keywords=r"sofa|couch|sectional|loveseat|canap[ée]|settee|chesterfield|futon|ottoman|divan|chaise|corner",
       exclude=r"Accessor|Cover|Cushion|Replacement|Parts"),
    _s("maison", "tables", "Tables",
       r"Furniture > Tables", (400, 8000),
       keywords=r"table|desk|bureau|console|nightstand|coffee|dining|vanity|workstation|stand",
       exclude=r"Replacement|Table Legs|Table Bases|Table Pads|Table Covers|Furniture Parts"),
    _s("maison", "rangements", "Meubles de rangement",
       r"Furniture > (Cabinets & Storage|Shelving)", (300, 6000),
       keywords=r"cabinet|shelf|shelves|wardrobe|sideboard|drawer|storage|bookcase|rack|armoire|commode|buffet|unit|chest|locker|organizer|stand|shelving",
       exclude=r"Replacement|Parts"),
    _s("maison", "miroirs", "Miroirs",
       r"Decor > Mirrors", (100, 3000),
       keywords=r"mirror|miroir"),

    # ============================ JOUETS (cœur) ======================
    _s("jouets", "vehicules-miniatures", "Véhicules miniatures",
       r"Toys & Games > Toys > Play Vehicles", (30, 600),
       keywords=r"\bcars?\b|truck|vehicle|die-?cast|model|racing|race|voiture|hot wheels|matchbox|jeep|suv|\bvan\b|\bbus\b|taxi|police|toy|1:\d+|scale|remote|monster|plane|airplane|aircraft|rocket|space|ship|train|tractor|construction|excavator|helicopter|boat|track"),
    _s("jouets", "peluches", "Peluches",
       r"Toys & Games > Toys > Dolls, Playsets & Toy Figures > Stuffed Animals|Baby Soothers > Plush Toys", (50, 600),
       keywords=r"plush|stuffed|teddy|soft|peluche|bear|bunny|animal|cuddly|toy|squishmallow|doll|pillow"),
    _s("jouets", "poupees", "Poupées",
       r"Toys & Games > Toys > Dolls, Playsets & Toy Figures > Dolls( >|$)", (60, 700),
       keywords=r"doll|poup[ée]e|barbie|baby|reborn|princess|bratz|fashion|girl",
       exclude=r"Accessor|Clothing|House"),
    _s("jouets", "jeux-de-construction", "Jeux de construction",
       r"Building Toys", (80, 1500),
       keywords=r"brick|block|lego|building|construction|set\b|stem|magnetic|tiles|assemble|kit|diy|model|marble|track|foam|interlocking",
       exclude=r"Accessor|Baseplates"),
    _s("jouets", "puzzles", "Puzzles",
       r"Puzzles", (30, 400),
       keywords=r"puzzle|jigsaw|piece|brain|cube", exclude=r"Accessor"),
    _s("jouets", "figurines", "Figurines",
       r"Action & Toy Figures", (60, 800),
       keywords=r"figure|figurine|action|hero|collectible|statue|toy", exclude=r"Accessor"),
    _s("jouets", "jeux-de-societe", "Jeux de société",
       r"Board Games", (80, 600),
       keywords=r"game|jeu|board|card|strategy|family|party", exclude=r"Accessor"),
    # ----------------------- JOUETS (compléments) ----------------------
    _s("jouets", "autres-jouets", "Autres jouets et jeux",
       r"^Toys & Games", (40, 1000),
       keywords=r"toy|play|kid|child|game|set\b|puzzle|doll|figure|jouet|baby|block|ball|fun|educational|gift|pretend|craft|learn",
       extra=True),
)

SUB_BY_KEY: dict[str, SubCategory] = {s.key: s for s in SUBCATEGORIES}

# Cœur avant compléments ; ordre de définition conservé dans chaque groupe
_MATCH_ORDER: tuple[SubCategory, ...] = tuple(sorted(SUBCATEGORIES, key=lambda s: s.extra))


def match_subcategory(taxonomy_path: str) -> SubCategory | None:
    """Retourne la sous-catégorie correspondant au chemin taxonomique (ou None)."""
    for sub in _MATCH_ORDER:
        if sub.matches_path(taxonomy_path):
            return sub
    return None


def core_subcategories(category_slug: str | None = None) -> list[SubCategory]:
    return [s for s in SUBCATEGORIES
            if not s.extra and (category_slug is None or s.category == category_slug)]


def extra_subcategories(category_slug: str | None = None) -> list[SubCategory]:
    return [s for s in SUBCATEGORIES
            if s.extra and (category_slug is None or s.category == category_slug)]


def subcategories_of(category_slug: str) -> list[SubCategory]:
    """Sous-catégories d'une catégorie : cœur puis compléments."""
    return core_subcategories(category_slug) + extra_subcategories(category_slug)
