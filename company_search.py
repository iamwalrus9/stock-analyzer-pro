"""Offline bilingual search labels; listings remain the source of ticker identity."""
# Common aliases, not a comprehensive English translation of the listing directory.
ALIASES = {
    "005930": ("삼성전자", "Samsung Electronics"), "035420": ("네이버", "NAVER"),
    "120030": ("조선선재", "Chosun Welding"), "000660": ("SK하이닉스", "SK Hynix"),
    "005380": ("현대자동차", "Hyundai Motor", "현대차"), "000270": ("기아", "Kia"),
    "035720": ("카카오", "Kakao"), "051910": ("LG화학", "LG Chem"),
    "006400": ("삼성SDI", "Samsung SDI"), "207940": ("삼성바이오로직스", "Samsung Biologics"),
    "373220": ("LG에너지솔루션", "LG Energy Solution"),
    "005490": ("POSCO홀딩스", "포스코", "POSCO Holdings"),
    "105560": ("KB금융", "KB Financial"), "055550": ("신한지주", "Shinhan Financial"),
    "086790": ("하나금융지주", "Hana Financial"), "032830": ("삼성생명", "Samsung Life"),
    "015760": ("한국전력", "KEPCO", "Korea Electric Power"), "017670": ("SK텔레콤", "SK Telecom"),
    "030200": ("케이티", "KT"), "035900": ("JYP Ent.", "JYP 엔터테인먼트"),
    "068270": ("셀트리온", "Celltrion"), "003550": ("엘지", "LG"),
    "AAPL": ("애플", "Apple"), "MSFT": ("마이크로소프트", "Microsoft"),
    "NVDA": ("엔비디아", "NVIDIA", "엔비디아"), "TSLA": ("테슬라", "Tesla"),
    "AMZN": ("아마존", "Amazon"), "GOOG": ("알파벳", "구글", "Google"),
    "GOOGL": ("알파벳", "구글", "Google"), "META": ("메타", "페이스북", "Facebook"),
    "NFLX": ("넷플릭스", "Netflix"), "AMD": ("에이엠디", "AMD"),
    "INTC": ("인텔", "Intel"), "AVGO": ("브로드컴", "Broadcom"),
    "BRK.B": ("버크셔 해서웨이", "Berkshire Hathaway"), "BRK.A": ("버크셔 해서웨이", "Berkshire Hathaway"),
    "JPM": ("제이피모건", "JPMorgan"), "V": ("비자", "Visa"), "MA": ("마스터카드", "Mastercard"),
    "KO": ("코카콜라", "Coca-Cola"), "PEP": ("펩시", "PepsiCo"),
    "WMT": ("월마트", "Walmart"), "COST": ("코스트코", "Costco"),
    "MCD": ("맥도날드", "McDonald's"), "DIS": ("디즈니", "Disney"),
    "PLTR": ("팔란티어", "Palantir"), "ORCL": ("오라클", "Oracle"),
    "CRM": ("세일즈포스", "Salesforce"), "ADBE": ("어도비", "Adobe"),
    "TSM": ("TSMC", "대만반도체"), "ASML": ("에이에스엠엘", "ASML"),
}
def search_label(code, directory):
    name, symbol = directory[code]
    # Keep both languages visible in every locale, plus the full provider ticker.
    parts = dict.fromkeys([*ALIASES.get(code, ()), name, symbol])
    return f"{code} · " + " / ".join(p for p in parts if p != code)
