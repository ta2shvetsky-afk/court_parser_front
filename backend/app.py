# app.py
import os
import time
from datetime import datetime, timedelta
from typing import List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SearchParams(BaseModel):
    dateFrom: str
    dateTo: str
    regionValue: str
    courtValue: str
    proceedingValue: str
    names: List[str]


def run_parser(p: SearchParams) -> str:
    start_date = datetime.strptime(p.dateFrom, "%Y-%m-%d")
    end_date = datetime.strptime(p.dateTo, "%Y-%m-%d")
    search_names = p.names

    # ===== Ключевая часть: настройки Chrome для Docker =====
    options = Options()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])

    # Обязательные параметры для работы в контейнере
    options.add_argument("--headless=new")          # без GUI
    options.add_argument("--no-sandbox")            # root-пользователь в контейнере должен отключить sandbox
    options.add_argument("--disable-dev-shm-usage") # избежать нехватки памяти /dev/shm
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")

    # Явно указать путь к Chromium (установлен через apt)
    options.binary_location = os.environ.get("CHROME_BIN", "/usr/bin/chromium")

    # Явно указать путь к chromedriver
    service = Service(os.environ.get("CHROMEDRIVER_PATH", "/usr/bin/chromedriver"))

    driver = webdriver.Chrome(service=service, options=options)
    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )

    def find_family_in_page(names):
        found_items = []
        try:
            table = driver.find_element(By.TAG_NAME, "table")
            for row in table.find_elements(By.TAG_NAME, "tr"):
                row_text = row.text
                for name in names:
                    if name.lower() in row_text.lower():
                        found_items.append(("таблица", name, row_text))
        except Exception:
            pass
        try:
            for para in driver.find_elements(By.TAG_NAME, "p"):
                p_text = para.text
                for name in names:
                    if name.lower() in p_text.lower():
                        found_items.append(("p-тег", name, p_text))
        except Exception:
            pass
        try:
            for cell in driver.find_elements(By.CSS_SELECTOR, "div.cell"):
                cell_text = cell.text
                for name in names:
                    if name.lower() in cell_text.lower():
                        found_items.append(("div.cell", name, cell_text))
        except Exception:
            pass
        return found_items

    out_lines = []
    out_lines.append("=" * 60)
    out_lines.append("ПОИСК ДЕЛ В СУДЕ")
    out_lines.append(f"Суд: {p.courtValue} (регион {p.regionValue}, тип {p.proceedingValue})")
    out_lines.append(f"Период: {start_date.strftime('%d.%m.%Y')} - {end_date.strftime('%d.%m.%Y')}")
    out_lines.append(f"ФИО: {', '.join(search_names)}")
    out_lines.append("=" * 60)

    try:
        driver.get("https://office.sud.kz")
        time.sleep(5)

        WebDriverWait(driver, 20).until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(@href, 'scheduleOfCases')]"))
        ).click()
        time.sleep(5)

        region_select = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, "//select[contains(@id, 'district-field')]"))
        )
        Select(region_select).select_by_value(p.regionValue)
        time.sleep(3)

        court_select = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, "//select[contains(@id, 'court-field')]"))
        )
        Select(court_select).select_by_value(p.courtValue)
        time.sleep(3)

        proceeding_select = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, "//select[contains(@id, 'caseType-field')]"))
        )
        Select(proceeding_select).select_by_value(p.proceedingValue)
        time.sleep(3)

        current_date = start_date
        found_count = 0
        day_num = 0
        total_days = (end_date - start_date).days + 1

        while current_date <= end_date:
            day_num += 1
            date_str = current_date.strftime("%d.%m.%Y")
            out_lines.append(f"\n[{day_num}/{total_days}] {date_str}")

            try:
                date_field = driver.find_element(
                    By.XPATH, "//input[contains(@class, 'datepicker') or contains(@id, 'date-field')]"
                )
                date_field.click()
                time.sleep(2)

                month_select = driver.find_element(
                    By.XPATH, "//select[contains(@class, 'ui-datepicker-month')]"
                )
                Select(month_select).select_by_value(str(current_date.month - 1))
                time.sleep(1)

                year_select = driver.find_element(
                    By.XPATH, "//select[contains(@class, 'ui-datepicker-year')]"
                )
                Select(year_select).select_by_value(str(current_date.year))
                time.sleep(1)

                day_cell = driver.find_element(
                    By.XPATH,
                    f"//a[contains(@class, 'ui-state-default') and text()='{current_date.day}']"
                )
                day_cell.click()
                time.sleep(2)

                search_button = driver.find_element(
                    By.XPATH, "//input[@type='submit' and @value='Іздеу']"
                )
                search_button.click()

                try:
                    WebDriverWait(driver, 20).until(
                        lambda d: (
                            len(d.find_elements(By.XPATH, "//table//tr")) > 1
                        ) or (
                            "табылған жоқ" in d.find_element(By.TAG_NAME, "body").text
                        )
                    )
                except Exception:
                    pass
                time.sleep(2)

                found_items = find_family_in_page(search_names)
                if found_items:
                    found_count += len(found_items)
                    out_lines.append(f"  НАЙДЕНО {len(found_items)}:")
                    for source, name, text in found_items:
                        out_lines.append(f"    [{source}] {name}: {text[:300]}")
                else:
                    body_text = driver.find_element(By.TAG_NAME, "body").text
                    if "табылған жоқ" in body_text:
                        out_lines.append("  нет дел")
                    else:
                        out_lines.append("  есть дела, но фамилия не найдена")

            except Exception as e:
                out_lines.append(f"  ОШИБКА: {str(e)[:120]}")

            current_date += timedelta(days=1)

            if day_num % 5 == 0:
                time.sleep(3)

        out_lines.append("\n" + "=" * 60)
        out_lines.append(f"ГОТОВО. Проверено дней: {day_num}. Найдено: {found_count}")
        out_lines.append("=" * 60)

    except Exception as e:
        import traceback
        out_lines.append(f"\nКРИТИЧЕСКАЯ ОШИБКА: {e}")
        out_lines.append(traceback.format_exc())
    finally:
        try:
            driver.quit()
        except Exception:
            pass

    return "\n".join(out_lines)


@app.post("/api/search")
def api_search(params: SearchParams):
    text = run_parser(params)
    return {"text": text}


@app.get("/")
def root():
    return {"status": "ok"}