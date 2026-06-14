
import time
from selenium import webdriver
from selenium.webdriver.edge.service import Service
from selenium.webdriver.edge.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from database import init_db, add_review
from sentiment_model import analyze_review



EDGE_DRIVER_PATH = "msedgedriver.exe" 
USER_ID_SCRAPER = -1             
MAX_REVIEWS_PER_VUZ = 3          


VUZ_LINKS = {
    28: "https://otzovik.com/reviews/mgtu_imeni_baumana_russia_moscow/",
    12: "https://otzovik.com/reviews/repetitorskiy_centr_mgu_imeni_m_v_lomonosova_russia_moscow/",
}



def create_driver():
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")

    service = Service(EDGE_DRIVER_PATH)
    return webdriver.Edge(service=service, options=options)



def collect_review_links(driver):
    print("🔍 Ищу ссылки на отзывы...")
    time.sleep(2)

    links = set()
    cards = driver.find_elements(By.CSS_SELECTOR, "a.review-title")

    for c in cards:
        href = c.get_attribute("href")
        if href and "review_" in href:
            links.add(href)

    print(f"✔ Найдено ссылок: {len(links)}")
    return list(links)


def parse_single_review(driver, url):
    print(f"➡ Открываю отзыв: {url}")
    driver.get(url)

    wait = WebDriverWait(driver, 10)

    try:
        body = wait.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "div.review-body.description")
            )
        )
        text = body.text.strip()
        return text
    except Exception:
        print("⚠ Не удалось извлечь текст")
        return None



def parse_vuz(vuz_id, url):
    driver = create_driver()
    driver.get(url)

    input("🧩 Если есть капча — пройди её и нажми Enter в консоли...")

    links = collect_review_links(driver)
    count = 0

    for link in links:
        if count >= MAX_REVIEWS_PER_VUZ:
            break

        text = parse_single_review(driver, link)
        if not text or len(text) < 50:
            continue

        print("📝 ОТЗЫВ:")
        print(text[:300], "...\n")

        ratings = analyze_review(text)
        print("📊", ratings)
        print("-" * 50)

        add_review(
            vuz_id=vuz_id,
            user_id=USER_ID_SCRAPER,
            review_text=text,
            ratings=ratings
        )

        count += 1
        time.sleep(3)

    driver.quit()



if __name__ == "__main__":
    init_db()

    for vuz_id, link in VUZ_LINKS.items():
        print("\n==============================")
        print(f"🏛 ВУЗ ID {vuz_id}")
        print(f"🌐 Открываю: {link}")
        parse_vuz(vuz_id, link)

    print("\n✅ Скрапинг завершён")
