"""
services/scraper_service.py - Dịch vụ cào dữ liệu báo cáo tồn kho từ NetSuite bằng Selenium.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
from urllib.parse import urljoin, urlsplit
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import requests

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from core.config import DATA_DIR, ensure_data_dir, load_settings
from core.exceptions import NetSuiteDownloadError, NetSuiteLoginError, ScraperError
from services.inventory_store import publish_inventory
from core.logger import setup_logger

logger = setup_logger("ScraperService")

# URL đăng nhập enterprise của NetSuite (tài khoản CPC1 9363397)
NETSUITE_LOGIN_URL = "https://9363397.app.netsuite.com/app/login/secure/enterpriselogin.nl"
COOKIE_FILE = DATA_DIR / ".ns_session.json"


class NetSuiteScraperService:
    """Quản lý phiên WebDriver để đăng nhập và tải file Excel từ NetSuite."""

    def __init__(
        self,
        email: str,
        password: str,
        url: str,
        download_dir: Optional[Union[str, Path]] = None,
        headless: bool = True,
        timeout: int = 45,
        download_timeout: int = 180,
    ):
        self.email = email.strip()
        self.password = password.strip()
        self.url = url.strip()
        self.download_dir = Path(download_dir) if download_dir else DATA_DIR
        self.headless = headless
        self.timeout = timeout
        self.download_timeout = download_timeout
        self.driver: Optional[webdriver.Chrome] = None
        self._tmp_profile: Optional[str] = None

        self.download_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_temp_files()
        self._init_driver()

    def _cleanup_temp_files(self) -> None:
        """Dọn dẹp tự động các file rác, file tải dang dở (.crdownload, .tmp)."""
        if not self.download_dir.exists():
            return
        try:
            for item in self.download_dir.iterdir():
                if item.is_file():
                    if item.suffix.lower() in [".crdownload", ".tmp", ".download"] or (
                        item.suffix.lower() in [".htm", ".html"] and "download" in item.name.lower()
                    ) or item.name.startswith("~$"):
                        try:
                            item.unlink(missing_ok=True)
                            logger.debug(f"Đã dọn dẹp file tạm: {item.name}")
                        except Exception:
                            pass
        except Exception as e:
            logger.debug(f"Lỗi dọn dẹp file tạm: {e}")

    def _init_driver(self) -> None:
        """Khởi tạo Chrome driver với options tối ưu cho chế độ headless."""
        try:
            logger.info("Đang cấu hình Chrome WebDriver...")
            options = Options()

            if self.headless:
                options.add_argument("--headless=new")

            # === Sandbox & GPU (bắt buộc cho Docker/Railway) ===
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-gpu")
            options.add_argument("--disable-setuid-sandbox")
            options.add_argument("--disable-software-rasterizer")

            # === Tối ưu tài nguyên cho container và chống treo ===
            options.add_argument("--window-size=1024,600")
            options.add_argument("--disable-hang-monitor")
            options.add_argument("--disable-breakpad")
            options.add_argument("--disable-crash-reporter")
            options.add_argument("--disable-background-networking")
            options.add_argument("--disable-sync")
            options.add_argument("--disable-translate")
            options.add_argument("--disable-default-apps")
            options.add_argument("--disable-component-update")
            options.add_argument("--disable-domain-reliability")
            options.add_argument("--no-first-run")
            options.add_argument("--mute-audio")

            # === Cô lập User Data Profile tránh xung đột lock ===
            self._tmp_profile = tempfile.mkdtemp(prefix="ns_chrome_")
            options.add_argument(f"--user-data-dir={self._tmp_profile}")

            # === Chống phát hiện bot ===
            options.add_argument("--disable-extensions")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_argument(
                "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"
            )

            download_path = str(self.download_dir.resolve())
            prefs = {
                "download.default_directory": download_path,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True,
                "safebrowsing.disable_download_protection": True,
                "profile.default_content_settings.popups": 0,
                "profile.default_content_setting_values.automatic_downloads": 1,
                # Tắt tải hình ảnh — tiết kiệm RAM & bandwidth (nút Tồn kho là input/button, không ảnh hưởng)
                "profile.managed_default_content_settings.images": 2,
            }
            options.add_experimental_option("prefs", prefs)
            # Cấu hình đường dẫn binary Chromium nếu chạy trên Linux / Docker / Railway
            chrome_bin = os.getenv("CHROME_BIN", "/usr/bin/chromium")
            if os.path.exists(chrome_bin):
                options.binary_location = chrome_bin
                logger.info(f"Sử dụng Chromium binary: {chrome_bin}")

            # Ưu tiên sử dụng chromedriver có sẵn của hệ thống (tránh lệch version trên Railway)
            chromedriver_path = os.getenv("CHROMEDRIVER_PATH", "/usr/bin/chromedriver")
            if os.path.exists(chromedriver_path):
                logger.info(f"Sử dụng system chromedriver: {chromedriver_path}")
                service = Service(executable_path=chromedriver_path)
            else:
                # Trên môi trường Windows / local dev, dùng ChromeDriverManager tự động
                try:
                    service = Service(ChromeDriverManager().install())
                except Exception as e:
                    logger.warning(f"Fallback sang mặc định Service do: {e}")
                    service = Service()

            self.driver = webdriver.Chrome(service=service, options=options)

            # Cấp quyền tải file qua DevTools Protocol trong chế độ Headless
            try:
                self.driver.execute_cdp_cmd(
                    "Browser.setDownloadBehavior",
                    {"behavior": "allow", "downloadPath": download_path, "eventsEnabled": True}
                )
            except Exception as cdp_err:
                logger.debug(f"CDP Browser.setDownloadBehavior: {cdp_err}")

            try:
                self.driver.execute_cdp_cmd(
                    "Page.setDownloadBehavior",
                    {"behavior": "allow", "downloadPath": download_path}
                )
            except Exception as cdp_err:
                logger.debug(f"CDP Page.setDownloadBehavior: {cdp_err}")

            self.driver.set_page_load_timeout(self.timeout)
            self.driver.implicitly_wait(5)
            logger.info("Khởi tạo Chrome WebDriver thành công.")

        except Exception as e:
            logger.error(f"Lỗi khởi tạo WebDriver: {e}", exc_info=True)
            self.close()
            raise ScraperError(f"Không thể khởi tạo Chrome: {e}") from e

    def _save_session_cookies(self) -> None:
        """Lưu cookie phiên làm việc NetSuite vào file JSON an toàn để tái sử dụng."""
        try:
            cookies = self.driver.get_cookies()
            with open(COOKIE_FILE, "w", encoding="utf-8") as f:
                json.dump(cookies, f, ensure_ascii=False)
            logger.info(f"Đã lưu an toàn phiên làm việc NetSuite ({len(cookies)} cookies) dưới dạng JSON.")
        except Exception as e:
            logger.debug(f"Không thể lưu cookies: {e}")

    def _try_login_with_cookies(self) -> bool:
        """Thử tái sử dụng session cookies JSON đã lưu để vào thẳng NetSuite mà không cần nhập mật khẩu."""
        if not COOKIE_FILE.exists():
            return False

        try:
            logger.info("Phát hiện phiên NetSuite đã lưu, đang kiểm tra đăng nhập bằng Session Cookies...")
            self.driver.get("https://9363397.app.netsuite.com/app/center/card.nl")
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                cookies = json.load(f)

            for cookie in cookies:
                try:
                    self.driver.add_cookie(cookie)
                except Exception:
                    pass

            self.driver.get("https://9363397.app.netsuite.com/app/center/card.nl")
            time.sleep(4)

            current_url = self.driver.current_url.lower()
            if "enterpriselogin" not in current_url and ("netsuite.com" in current_url or "oracle.com" in current_url):
                logger.info(f"Đăng nhập NetSuite bằng Session Cookies thành công! URL: {self.driver.current_url}")
                return True
            else:
                logger.info("Session Cookies đã hết hạn, tiến hành đăng nhập bình thường.")
                COOKIE_FILE.unlink(missing_ok=True)
        except Exception as e:
            logger.debug(f"Lỗi khi nạp session cookies: {e}")
            COOKIE_FILE.unlink(missing_ok=True)

        return False

    def login(self) -> bool:
        """Đăng nhập vào NetSuite (ưu tiên tái sử dụng Cookie để bảo vệ tài khoản)."""
        if not self.driver:
            raise ScraperError("WebDriver chưa được khởi tạo.")

        # 1. Thử đăng nhập nhanh bằng session cookie đã lưu để tránh phải nhập password nhiều lần
        if self._try_login_with_cookies():
            return True

        if not self.email or not self.password:
            raise NetSuiteLoginError("Email hoặc mật khẩu chưa được cung cấp.")

        try:
            logger.info(f"Mở trang đăng nhập NetSuite: {NETSUITE_LOGIN_URL}")
            self.driver.get(NETSUITE_LOGIN_URL)
            time.sleep(5)  # Chờ JavaScript render form đăng nhập

            wait = WebDriverWait(self.driver, self.timeout)

            # 1. Tìm ô nhập Email (timeout ngắn mỗi selector, thử nhanh)
            email_elem = None
            email_selectors = [
                (By.ID, "email"),
                (By.NAME, "email"),
                (By.CSS_SELECTOR, "input[type='email']"),
                (By.CSS_SELECTOR, "input[type='text']"),
                (By.ID, "userName"),
                (By.NAME, "userName"),
                (By.CSS_SELECTOR, "input.login-page-input"),
                (By.XPATH, "//input[@id='email' or @name='email' or @type='email']"),
                (By.XPATH, "//input[contains(@id,'email') or contains(@id,'user') or contains(@name,'email')]"),
            ]
            short_wait = WebDriverWait(self.driver, 10)
            for by, selector in email_selectors:
                try:
                    email_elem = short_wait.until(EC.visibility_of_element_located((by, selector)))
                    if email_elem:
                        logger.debug(f"Tìm thấy ô email bằng selector: {by}={selector}")
                        break
                except TimeoutException:
                    continue

            if not email_elem:
                logger.error("Không tìm thấy trường nhập email NetSuite.")
                return False

            email_elem.clear()
            email_elem.send_keys(self.email)
            logger.info(f"Đã nhập email: {self.email}")

            # 2. Tìm ô nhập Password
            password_elem = None
            password_selectors = [
                (By.ID, "password"),
                (By.NAME, "password"),
                (By.CSS_SELECTOR, "input[type='password']"),
                (By.XPATH, "//input[@id='password' or @name='password' or @type='password']"),
            ]
            for by, selector in password_selectors:
                try:
                    password_elem = short_wait.until(EC.visibility_of_element_located((by, selector)))
                    if password_elem:
                        logger.debug(f"Tìm thấy ô password bằng selector: {by}={selector}")
                        break
                except TimeoutException:
                    continue

            if not password_elem:
                logger.error("Không tìm thấy trường nhập mật khẩu NetSuite.")
                return False

            password_elem.clear()
            password_elem.send_keys(self.password)
            logger.info("Đã nhập mật khẩu.")

            # 3. Tìm và bấm nút Submit
            submit_elem = None
            submit_selectors = [
                (By.ID, "loginButton"),
                (By.ID, "login-submit"),
                (By.CSS_SELECTOR, "input[type='submit'], button[type='submit'], #loginButton, #login-submit"),
                (By.XPATH, "//button[@type='submit'] | //input[@type='submit'] | //button[contains(.,'Log In')]"),
            ]
            for by, selector in submit_selectors:
                try:
                    submit_elem = self.driver.find_element(by, selector)
                    if submit_elem and submit_elem.is_displayed():
                        break
                except NoSuchElementException:
                    continue

            if submit_elem:
                try:
                    submit_elem.click()
                except ElementClickInterceptedException:
                    self.driver.execute_script("arguments[0].click();", submit_elem)
            else:
                password_elem.submit()

            logger.info("Đã bấm đăng nhập, đang chờ chuyển hướng...")

            # Chờ URL thay đổi thông minh (tối đa 30 giây, poll mỗi 2 giây)
            login_success = False
            for attempt in range(15):  # 15 × 2s = 30 giây
                time.sleep(2)
                current_url = self.driver.current_url.lower()
                page_title = self.driver.title

                # Đăng nhập thành công: URL không còn trên trang login
                if "enterpriselogin" not in current_url and ("netsuite.com" in current_url or "oracle.com" in current_url):
                    logger.info(f"Đăng nhập NetSuite thành công! URL: {self.driver.current_url}")
                    self._save_session_cookies()
                    return True

                # Kiểm tra nếu đã vào trang chính
                if "card.nl" in current_url or "home.nl" in current_url or "center" in current_url:
                    logger.info(f"Đăng nhập NetSuite thành công (redirect chậm)! URL: {self.driver.current_url}")
                    self._save_session_cookies()
                    return True

                # Nếu URL đã thay đổi (không còn enterpriselogin) → có thể thành công
                if attempt == 3:
                    logger.debug(f"Đang chờ redirect... URL: {self.driver.current_url} | Title: {page_title}")

            # Hết 30 giây, kiểm tra lần cuối
            current_url = self.driver.current_url.lower()

            # Log debug chi tiết để chẩn đoán lỗi
            logger.warning(f"Chưa xác nhận đăng nhập thành công sau 30 giây. URL: {self.driver.current_url}")
            logger.warning(f"Page title: {self.driver.title}")

            # Tìm thông báo lỗi trên trang (sai mật khẩu, tài khoản bị khóa...)
            try:
                error_elems = self.driver.find_elements(By.CSS_SELECTOR, ".login-page-error, .alert-error, .error-message, [class*='error'], [class*='alert']")
                for elem in error_elems:
                    text = elem.text.strip()
                    if text:
                        logger.error(f"Thông báo lỗi trên trang NetSuite: {text}")
            except Exception:
                pass

            return "card.nl" in current_url or "home.nl" in current_url or "center" in current_url

        except Exception as e:
            logger.error(f"Lỗi đăng nhập NetSuite: {e}", exc_info=True)
            return False

    def download_inventory(self) -> Optional[str]:
        """Điều hướng tới trang báo cáo tồn kho và bấm nút Tồn kho để tải file."""
        if not self.driver:
            raise ScraperError("WebDriver chưa sẵn sàng.")

        existing_files = {
            f.name: f.stat().st_mtime
            for f in self.download_dir.iterdir()
            if f.is_file() and not f.name.startswith("~$")
        }

        start_time = time.time()

        try:
            logger.info(f"Mở trang báo cáo tồn kho: {self.url}")
            self.driver.get(self.url)

            # Chờ trang tải hoàn tất và các client script của NetSuite (RequireJS/SuiteScript) nạp xong
            time.sleep(6)

            wait = WebDriverWait(self.driver, self.timeout)

            # Tìm nút Tồn kho theo ID custpage_btn_ton_kho
            download_btn = None
            try:
                download_btn = wait.until(
                    EC.presence_of_element_located((By.ID, "custpage_btn_ton_kho"))
                )
                logger.info("Tìm thấy nút Tồn kho (id=custpage_btn_ton_kho).")
            except TimeoutException:
                # Fallback tìm kiếm
                for by, sel in [
                    (By.XPATH, "//input[@id='custpage_btn_ton_kho' or @name='custpage_btn_ton_kho']"),
                    (By.XPATH, "//button[@id='custpage_btn_ton_kho']"),
                    (By.XPATH, "//input[@value='Tồn kho' or contains(@value, 'Tồn kho')]"),
                ]:
                    try:
                        download_btn = self.driver.find_element(by, sel)
                        if download_btn.is_displayed():
                            break
                    except NoSuchElementException:
                        continue

            if not download_btn:
                raise NetSuiteDownloadError("Không tìm thấy nút 'Tồn kho' trên trang báo cáo NetSuite.")

            # Chờ cho đến khi RequireJS của NetSuite nạp xong event handlers
            for _ in range(8):
                onclick_attr = download_btn.get_attribute("onclick") or ""
                if "require([], function(){ null; });" not in onclick_attr:
                    break
                time.sleep(1)

            onclick_attr = download_btn.get_attribute("onclick") or ""
            href_attr = download_btn.get_attribute("href") or ""
            logger.info(f"Nút Tồn kho sau khi khởi tạo JS - onclick: '{onclick_attr}' | href: '{href_attr}'")

            # Ghi nhận danh sách file trước khi bấm download
            existing_files = {
                f.name: f.stat().st_mtime
                for f in self.download_dir.iterdir()
                if f.is_file() and not f.name.startswith("~$")
            }

            download_path = str(self.download_dir.resolve())

            # Kích hoạt cấp quyền tải file cho Chrome qua cả 2 giao thức (Chromium send_command + CDP)
            try:
                self.driver.command_executor._commands["send_command"] = (
                    "POST",
                    "/session/$sessionId/chromium/send_command",
                )
                self.driver.execute(
                    "send_command",
                    {
                        "cmd": "Page.setDownloadBehavior",
                        "params": {"behavior": "allow", "downloadPath": download_path},
                    },
                )
            except Exception as cmd_err:
                logger.debug(f"send_command setDownloadBehavior: {cmd_err}")

            try:
                self.driver.execute_cdp_cmd(
                    "Browser.setDownloadBehavior",
                    {"behavior": "allow", "downloadPath": download_path, "eventsEnabled": True}
                )
                self.driver.execute_cdp_cmd(
                    "Page.setDownloadBehavior",
                    {"behavior": "allow", "downloadPath": download_path}
                )
            except Exception as cdp_err:
                logger.debug(f"CDP setDownloadBehavior: {cdp_err}")

            # Bấm nút download qua cả Selenium Click và DispatchEvent / jQuery Event
            try:
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", download_btn)
                time.sleep(1)
                download_btn.click()
            except Exception:
                pass

            # Kích hoạt sự kiện click qua JavaScript để kích hoạt mọi listener đã đăng ký trên NetSuite
            js_trigger = """
            var btn = arguments[0];
            if (window.jQuery) {
                window.jQuery(btn).trigger('click');
            }
            var evt = new MouseEvent('click', {
                bubbles: true,
                cancelable: true,
                view: window
            });
            btn.dispatchEvent(evt);
            """
            try:
                self.driver.execute_script(js_trigger, download_btn)
            except Exception as js_err:
                logger.debug(f"JS trigger: {js_err}")

            click_time = time.time()
            logger.info("Đã bấm nút tải báo cáo tồn kho, đang chờ NetSuite xuất và tải file về...")

            # Nếu NetSuite mở tab / popup mới, kích hoạt quyền tải trên tất cả các tab
            time.sleep(3)
            if len(self.driver.window_handles) > 1:
                logger.info(f"Phát hiện {len(self.driver.window_handles)} tab trình duyệt, kích hoạt download behavior trên tất cả các tab.")
                for handle in self.driver.window_handles:
                    try:
                        self.driver.switch_to.window(handle)
                        self.driver.execute_cdp_cmd(
                            "Page.setDownloadBehavior",
                            {"behavior": "allow", "downloadPath": download_path}
                        )
                    except Exception:
                        pass

            # Chờ hoàn tất tải file với click_time
            downloaded_path = self._wait_for_download(click_time, existing_files)
            if downloaded_path:
                logger.info(f"Tải file thành công: {downloaded_path}")
                return str(downloaded_path)

            # Fallback: Nếu có URL trong onclick/href, tải trực tiếp bằng session HTTP
            target_url = None
            for attr in [onclick_attr, href_attr]:
                match = re.search(r"['\"](https?://[^'\"]+|/[^'\"]+)['\"]", attr)
                if match:
                    target_url = match.group(1)
                    break

            if target_url:
                direct_path = self._download_via_requests(target_url)
                if direct_path:
                    return str(direct_path)

            raise NetSuiteDownloadError("Quá thời gian chờ tải file báo cáo tồn kho.")

        except Exception as e:
            logger.error(f"Lỗi khi tải báo cáo tồn kho: {e}", exc_info=True)
            raise

    def _download_via_requests(self, download_url: str) -> Optional[Path]:
        """Tải file trực tiếp qua HTTP requests sử dụng cookie phiên làm việc của NetSuite."""
        try:
            download_url = urljoin("https://9363397.app.netsuite.com",download_url)
            parsed = urlsplit(download_url)
            if parsed.scheme != "https" or not (parsed.hostname == "netsuite.com" or (parsed.hostname or "").endswith(".netsuite.com")):
                raise NetSuiteDownloadError("URL tải về không thuộc NetSuite.")

            logger.info("Thử tải trực tiếp qua HTTP requests từ NetSuite.")
            session = requests.Session()
            for cookie in self.driver.get_cookies():
                session.cookies.set(cookie["name"], cookie["value"], domain=cookie.get("domain", ""))

            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                "Referer": self.url,
            }

            # Follow only HTTPS NetSuite redirects, closing all HTTP bodies.
            try:
                for _ in range(4):
                    with session.get(download_url,headers=headers,stream=True,timeout=120,allow_redirects=False) as resp:
                        if resp.is_redirect:
                            download_url = urljoin(download_url,resp.headers["location"])
                            parsed = urlsplit(download_url)
                            if parsed.scheme!="https" or not (parsed.hostname=="netsuite.com" or (parsed.hostname or "").endswith(".netsuite.com")):
                                return None
                            continue
                        if resp.status_code != 200:
                            return None
                        cd = resp.headers.get("content-disposition","")
                        fname = cd.split("filename=")[-1].strip("\\\"' ") if "filename=" in cd else "Bao_cao_ton_kho.xlsx"
                        fname = fname.replace("\\\\","/").split("/")[-1]
                        if Path(fname).suffix.lower() not in (".xlsx",".xls"):
                            return None
                        target_path = self.download_dir / fname
                        size = 0
                        with target_path.open("wb") as f:
                            for chunk in resp.iter_content(1024*1024):
                                size += len(chunk)
                                if size > 25*1024*1024:
                                    raise NetSuiteDownloadError("Báo cáo tải về vượt quá 25 MB.")
                                f.write(chunk)
                        return target_path if size else None
            finally:
                session.close()
        except Exception as e:
            logger.warning(f"Tải qua HTTP requests không thành công: {e}")
        return None

    def _wait_for_download(self, start_time: float, existing_files: Dict[str, float]) -> Optional[Path]:
        """Chờ file mới xuất hiện trong thư mục tải về và nhả file lock."""
        end_time = start_time + self.download_timeout
        last_log_time = start_time

        while time.time() < end_time:
            time.sleep(2)
            elapsed = int(time.time() - start_time)

            if time.time() - last_log_time >= 15:
                logger.info(f"Đang chờ tải file từ NetSuite... ({elapsed}s / {self.download_timeout}s)")
                last_log_time = time.time()

            current_files = os.listdir(self.download_dir)

            # Kiểm tra nếu đang còn file tạm
            downloading_temps = [f for f in current_files if f.endswith((".crdownload", ".tmp", ".download"))]
            if downloading_temps:
                logger.info(f"Phát hiện dữ liệu đang tải về: {downloading_temps}")
                continue

            candidates = []
            for fname in current_files:
                fpath = self.download_dir / fname
                if not fpath.is_file() or fname.startswith("~$") or fname.startswith("."):
                    continue

                if not fname.lower().endswith((".xlsx", ".xls")):
                    continue

                try:
                    mtime = fpath.stat().st_mtime
                    size = fpath.stat().st_size
                except OSError:
                    continue

                is_new = fname not in existing_files
                is_updated = fname in existing_files and mtime > existing_files[fname]

                if (is_new or is_updated) and mtime >= (start_time - 5) and size > 0:
                    candidates.append((fpath, mtime))

            if candidates:
                candidates.sort(key=lambda x: x[1], reverse=True)
                target = candidates[0][0]
                time.sleep(2)
                if target.exists() and target.stat().st_size > 0:
                    logger.info(f"Tìm thấy file tải về: {target.name} ({target.stat().st_size:,} bytes) sau {elapsed}s")
                    return target

        return None

    def close(self) -> None:
        """Đóng trình duyệt, giải phóng tài nguyên và dọn sạch file tạm."""
        if self.driver:
            logger.info("Đang đóng trình duyệt WebDriver...")
            try:
                self.driver.quit()
            except Exception as e:
                logger.warning(f"Lỗi khi đóng WebDriver: {e}")
            finally:
                self.driver = None
        if self._tmp_profile:
            try:
                shutil.rmtree(self._tmp_profile, ignore_errors=True)
                logger.debug(f"Đã dọn dẹp profile tạm: {self._tmp_profile}")
            except Exception as e:
                logger.debug(f"Lỗi dọn dẹp profile tạm: {e}")
            finally:
                self._tmp_profile = None
        self._cleanup_temp_files()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


_scraper_execution_lock = threading.Lock()


def run_scraper_task(settings: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    """Hàm wrapper thực thi toàn bộ luồng cào dữ liệu từ NetSuite."""
    if not _scraper_execution_lock.acquire(blocking=False):
        logger.warning("Đã có tác vụ cào dữ liệu NetSuite đang thực thi.")
        return False, "Tác vụ cào dữ liệu NetSuite đang chạy. Vui lòng chờ!"

    try:
        ensure_data_dir()

        if settings is None:
            settings = load_settings()

        ns_config = settings.get("netsuite", {})
        email = ns_config.get("email", "").strip()
        password = ns_config.get("password", "").strip()
        url = ns_config.get("url", "").strip()

        if not email:
            return False, "Chưa cấu hình Email NetSuite trong Settings."
        if not password:
            return False, "Chưa cấu hình Mật khẩu NetSuite trong Settings."
        if not url:
            return False, "Chưa cấu hình URL báo cáo tồn kho trong Settings."

        try:
            with tempfile.TemporaryDirectory(prefix="cpc1-netsuite-") as tmp:
                with NetSuiteScraperService(email=email,password=password,url=url,download_dir=tmp,headless=True) as scraper:
                    if not scraper.login():
                        return False, "Đăng nhập NetSuite thất bại. Vui lòng kiểm tra lại email/mật khẩu."
                    file_path = scraper.download_inventory()
                    if not file_path:
                        return False, "Không thể tải file báo cáo tồn kho."
                    source = Path(file_path).resolve()
                    if not source.is_relative_to(Path(tmp).resolve()):
                        return False, "Đường dẫn file tải về không hợp lệ."
                    path, rows = publish_inventory(source,source.name,replace_original=True)
                return True, f"Tải dữ liệu thành công: {path.name} ({rows:,} dòng)"

        except Exception as e:
            logger.error(f"Lỗi trong quá trình cào dữ liệu: {e}", exc_info=True)
            return False, f"Lỗi cào dữ liệu NetSuite: {str(e)}"
    finally:
        _scraper_execution_lock.release()
