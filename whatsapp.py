import time
import urllib.parse
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from ai import get_ai_reply
from database import db


options = Options()
options.add_argument("--start-maximized")
options.add_argument(r"--user-data-dir=C:\whatsapp-profile")

driver = webdriver.Chrome(options=options)
wait = WebDriverWait(driver, 10)  # Standard Wait

db.init_db()


print("Opening WhatsApp Web...")
driver.get("https://web.whatsapp.com")

long_wait = WebDriverWait(driver, 90)
print("Please scan the QR code if prompted...")

try:
    long_wait.until(
        EC.any_of(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'div[contenteditable="true"]')),
            EC.presence_of_element_located((By.ID, 'pane-side')),
            EC.presence_of_element_located((By.CSS_SELECTOR, 'header'))
        )
    )
    print("WhatsApp Connected Successfully!\n")
except TimeoutException:
    print("Error: QR Code scan time limit exceeded or page failed to load.")

processed_messages: set[str] = set()


import time
from selenium.webdriver.common.by import By


def open_chat(row):
    """Opens an unread chat and waits for the main chat pane to render."""
    try:
        # Click on the chat row
        try:
            row.click()
        except Exception:
            driver.execute_script("arguments[0].click();", row)

        # Give WhatsApp Web enough time to open and render the active chat pane
        time.sleep(2)

    except Exception as e:
        print(f"open_chat error: {e}")


def get_last_message():
    """Extracts text using broad DOM targeting for latest WhatsApp Web updates."""
    for _ in range(3):
        try:
            # 1. Target main chat pane
            main_panes = driver.find_elements(By.XPATH, '//div[@id="main"]')
            if not main_panes:
                time.sleep(0.5)
                continue

            main_pane = main_panes[0]

            # 2. Target incoming message containers using multiple attributes
            incoming_bubbles = main_pane.find_elements(
                By.XPATH, 
                './/div[contains(@class, "message-in") or contains(@data-id, "false_")]'
            )

            # Fallback: Check for pre-plain-text attribute if class matches failed
            if not incoming_bubbles:
                incoming_bubbles = main_pane.find_elements(
                    By.XPATH, 
                    './/div[@data-pre-plain-text]'
                )

            if not incoming_bubbles:
                time.sleep(0.5)
                continue

            # Target the last incoming message
            last_incoming = incoming_bubbles[-1]

            # 3. Extract text from inner message span
            spans = last_incoming.find_elements(
                By.XPATH,
                './/span[contains(@class, "selectable-text")] | .//span[@dir="ltr" or @dir="auto"]'
            )

            valid_texts = []
            for s in spans:
                txt = s.text.strip()
                # Filter out timestamp strings like "3:44 am"
                if txt and not (
                    len(txt) <= 10 and (":" in txt or "am" in txt.lower() or "pm" in txt.lower())
                ):
                    valid_texts.append(txt)

            if valid_texts:
                # Return the main body text
                return valid_texts[0]

            # 4. Fallback: Entire text block inside the bubble
            raw_text = last_incoming.text.strip()
            if raw_text:
                lines = [l.strip() for l in raw_text.split('\n') if l.strip()]
                clean_lines = [
                    l for l in lines 
                    if not (len(l) <= 10 and (":" in l or "am" in l.lower() or "pm" in l.lower()))
                ]
                if clean_lines:
                    return clean_lines[0]

        except Exception as e:
            print(f"get_last_message error: {e}")

        time.sleep(0.5)

    return None
    
def get_chat_name():
    """Extracts chat name directly using data-testid from the DOM."""
    try:
        # Method 1: Target cell-frame-title directly
        title_elements = driver.find_elements(
            By.CSS_SELECTOR, 
            'div[data-testid="cell-frame-title"] span[title]'
        )
        if title_elements:
            chat_name = title_elements[0].get_attribute("title")
            if chat_name and chat_name.strip():
                return chat_name.strip()

        # Method 2: Header title fallback
        header_title = driver.find_elements(
            By.CSS_SELECTOR, 
            'header div[title], header span[title]'
        )
        for el in header_title:
            t = el.get_attribute("title")
            if t and t.strip():
                return t.strip()

        return None
    except Exception as e:
        print(f"get_chat_name error: {e}")
        return None


def get_unread_rows():
    """Finds all unread chat rows using the verified cell-frame-container."""
    try:
        # Locate unread badges
        badges = driver.find_elements(
            By.CSS_SELECTOR,
            'span[data-testid="icon-unread-count"]'
        )

        rows = []
        for badge in badges:
            try:
                # Find the main chat row container provided in your HTML
                row = badge.find_element(
                    By.XPATH,
                    "./ancestor::div[@data-testid='cell-frame-container']"
                )
                rows.append(row)
            except Exception as e:
                print(f"ROW ERROR: {e}")

        return rows
    except Exception as e:
        print(f"get_unread_rows error: {e}")
        return []


def send_message(reply):
    """Send a WhatsApp message safely."""

    try:
        if not reply or not reply.strip():
            print("send_message: Empty reply.")
            return False

        input_box = wait.until(
            EC.element_to_be_clickable(
                (
                    By.CSS_SELECTOR,
                    'footer div[contenteditable="true"], '
                    'div[data-testid="conversation-compose-box-input"]'
                )
            )
        )

        input_box.click()

        lines = reply.strip().splitlines()

        for index, line in enumerate(lines):
            input_box.send_keys(line)

            if index < len(lines) - 1:
                input_box.send_keys(Keys.SHIFT, Keys.ENTER)

        input_box.send_keys(Keys.ENTER)

        return True

    except Exception as e:
        print(f"send_message error: {e}")
        return False



def should_skip(message):
    if not message:
        return True
    text = message.lower()
    blocked = ["photo", "video", "sticker", "gif", "voice message", "document", "location", "contact", "__media__"]
    return any(item in text for item in blocked)


def is_group_chat():
    """Returns True if the currently open WhatsApp chat is a group."""
    try:
        return driver.execute_script("""
            const header = document.querySelector('header[data-testid="conversation-header"]');

            if (!header) {
                return false;
            }

            // Method 1: Check for WhatsApp's group icon
            const groupIcon = header.querySelector('title');
            if (groupIcon && groupIcon.textContent.trim() === 'ic-group-filled') {
                return true;
            }

            // Method 2: Check group subtitle
            const subtitle = header.querySelector(
                'div[data-testid="chat-subtitle"]'
            );

            if (subtitle) {
                const text = (
                    subtitle.innerText ||
                    subtitle.getAttribute('title') ||
                    ''
                ).trim();

                // Group subtitle normally contains multiple participants
                // and "You"
                if (text.includes('You') && text.includes(',')) {
                    return true;
                }
            }

            return false;
        """)

    except Exception as e:
        print(f"is_group_chat error: {e}")
        return False


def process_active_chat():
    """Process ONLY new incoming messages from currently open chat."""
    try:
        if is_group_chat():
            return False

        chat_name = get_chat_name()
        if not chat_name:
            return False

        message = get_last_message()
        if not message:
            return False

        if should_skip(message):
            return False

        unique_key = f"{chat_name}|{message}"

        # Prevent duplicate processing / self-looping
        if unique_key in processed_messages:
            return False

        print("\n========================================")
        print("⚡ NEW REAL CUSTOMER MESSAGE DETECTED")
        print("========================================")
        print(f"Chat    : {chat_name}")
        print(f"Message : {message}")

        # Mark key as processed BEFORE sending AI reply to prevent double triggers
        processed_messages.add(unique_key)

        customer = db.get_or_create_customer(chat_name)
        customer_id = customer["id"] if "id" in customer else customer.get("customer_id")

        # Save incoming message
        db.save_message(customer_id, "customer", message)

        print("Generating AI response...")
        reply = get_ai_reply(str(customer_id), message)

        print(f"\nAI REPLY:\n{reply}")

        # Save AI reply
        db.save_message(customer_id, "bot", reply)

        print("Sending WhatsApp reply...")
        success = send_message(reply)

        if success:
            print(f"Reply sent successfully to {chat_name}!")
            # Add a small delay to allow DOM to render sent bubble
            time.sleep(1.5)
        else:
            print(f"Failed to send reply to {chat_name}")

        print("========================================\n")
        return True

    except Exception as e:
        import traceback
        print("\nprocess_active_chat ERROR:")
        traceback.print_exc()
        return False


def process_chat(row):
    """Process one unread WhatsApp chat."""

    try:
        print("\n========== PROCESS CHAT START ==========")

        # 1. Open chat
        print("1. Opening unread chat...")
        open_chat(row)

        time.sleep(1)

        # 2. Check group
        print("2. Checking group...")
        group = is_group_chat()
        print(f"is_group_chat = {group}")

        if group:
            print("GROUP CHAT -> SKIPPED")
            return

        # 3. Get chat name
        print("3. Getting chat name...")
        chat_name = get_chat_name()
        print(f"   Chat name = {chat_name}")

        # 4. Get message
        print("4. Getting last message...")
        message = get_last_message()
        print(f"   Message = {message}")

        if not message:
            print("MESSAGE IS NONE -> RETURN")
            return

        # 5. Media check
        print("5. Checking message...")
        if should_skip(message):
            print("Message skipped")
            return

        # 6. Unique key
        unique_key = f"{chat_name}_{message}"

        if unique_key in processed_messages:
            print("Already processed")
            return

        print("\n MESSAGE FOUND!")
        print(f"   Chat    : {chat_name}")
        print(f"   Message : {message}")

        # 7. Database
        print("6. Creating/getting customer...")

        customer = db.get_or_create_customer(chat_name)

        print(f"   Customer: {customer}")

        # 8. Save incoming message
        print("7. Saving customer message...")

        db.save_message(
            customer["customer_id"],
            "customer",
            message
        )

        # 9. AI
        print("8. Generating AI response...")

        reply = get_ai_reply(
            str(customer["customer_id"]),
            message
        )

        print(f"\nAI REPLY:\n{reply}")

        # 10. Save bot reply
        print("9. Saving bot reply...")

        db.save_message(
            customer["customer_id"],
            "bot",
            reply
        )

        # 11. Send WhatsApp message
        print("10. Sending WhatsApp reply...")

        success = send_message(reply)

        print(f"   send_message result = {success}")

        if success:
            processed_messages.add(unique_key)
            print(f"\nReply sent successfully to {chat_name}!")

        else:
            print("\nWhatsApp message was NOT sent.")

    except Exception as e:

        import traceback

        print("\nPROCESS CHAT ERROR:")
        traceback.print_exc()

    finally:
        print("========== PROCESS CHAT END ==========\n")


def process_one_outbound_message():
    pending_list = db.get_pending_outbound_messages(limit=1)
    if not pending_list:
        return False

    task = pending_list[0]
    task_id = task["id"]
    phone = task["phone_number"]
    msg = task["message"]

    print(f"\n[OUTBOUND CAMPAIGN] Sending message to NEW number: {phone}...")

    try:
        encoded_msg = urllib.parse.quote(msg)
        url = f"https://web.whatsapp.com/send?phone={phone}&text={encoded_msg}"
        driver.get(url)

        send_btn_selector = 'button[aria-label="Send"], span[data-icon="send"]'
        send_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, send_btn_selector))
        )
        
        time.sleep(1)
        send_button.click()
        time.sleep(2)

        db.mark_outbound_sent(task_id, status="sent")
        customer = db.get_or_create_customer(phone)
        db.save_message(customer["customer_id"], "bot", msg)

        print(f"Outbound message sent to {phone}!")
        time.sleep(10)
        return True

    except Exception as e:
        print(f"Failed to send outbound message to {phone}: {e}")
        db.mark_outbound_sent(task_id, status="failed")
        return True


if __name__ == "__main__":
    print("Bot Listener Loop Active! Waiting for incoming messages...\n")
    loop_counter = 0

    while True:
        try:
            loop_counter += 1
            if loop_counter % 20 == 0:
                print("Listening for messages...")

            # Priority 1: Check Currently Open Active Chat
            if process_active_chat():
                time.sleep(0.5)
                continue

            # Priority 2: Check Unread Sidebar Chats
            unread_rows = get_unread_rows()
            if unread_rows:
                process_chat(unread_rows[0])
                time.sleep(0.5)
                continue

            # Priority 3: Process Outbound Campaigns
            outbound_processed = process_one_outbound_message()

            time.sleep(0.5)

        except Exception as e:
            print("Main Loop Error:", e)
            time.sleep(1)
