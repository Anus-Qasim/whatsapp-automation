import os
import json
import logging
import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabaseManager:
    """Professional Database Handler for WhatsApp Restaurant Bot."""

    def __init__(self):
        self.config = {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": int(os.getenv("DB_PORT", 3306)),
            "database": os.getenv("DB_NAME", "restaurant_db"),
            "user": os.getenv("DB_USER", "root"),
            "password": os.getenv("DB_PASSWORD", ""),
        }

    def _get_connection(self):
        """Creates and returns a new MySQL database connection."""
        try:
            return mysql.connector.connect(**self.config)
        except Error as err:
            logger.error(f"Database Connection Error: {err}")
            raise err

    def init_db(self):
        """Initializes all necessary database tables and views."""
        conn = self._get_connection()
        cur = conn.cursor()

        try:
            tables = {
                # CUSTOMERS
                "customers": """
                    CREATE TABLE IF NOT EXISTS customers (
                        customer_id INT AUTO_INCREMENT PRIMARY KEY,
                        phone VARCHAR(50) UNIQUE NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """,
                # MESSAGES
                "messages": """
                    CREATE TABLE IF NOT EXISTS messages (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        customer_id INT NOT NULL,
                        role VARCHAR(20) NOT NULL,
                        content TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (customer_id)
                            REFERENCES customers(customer_id)
                            ON DELETE CASCADE
                    )
                """,
                # ORDERS
                "orders": """
                    CREATE TABLE IF NOT EXISTS orders (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        customer_id INT NOT NULL,
                        items TEXT NOT NULL,
                        total DECIMAL(10,2) NOT NULL,
                        delivery_address TEXT NULL,
                        status VARCHAR(30) DEFAULT 'pending',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (customer_id)
                            REFERENCES customers(customer_id)
                            ON DELETE CASCADE
                    )
                """,
                # OUTBOUND MESSAGES
                "outbound_messages": """
                    CREATE TABLE IF NOT EXISTS outbound_messages (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        customer_id INT NOT NULL,
                        chat_id VARCHAR(100) NOT NULL,
                        message TEXT NOT NULL,
                        status VARCHAR(20) DEFAULT 'pending',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (customer_id)
                            REFERENCES customers(customer_id)
                            ON DELETE CASCADE
                    )
                """,
            }

            for table_name, table_sql in tables.items():
                cur.execute(table_sql)
                logger.info(f"Table '{table_name}' verified/created.")

            # VIEW FIX: Changed c.id -> c.customer_id
            create_view_query = """
                CREATE OR REPLACE VIEW customer_details AS
                SELECT
                    c.customer_id,
                    c.phone AS phone_no,
                    o.id AS order_id,
                    o.items AS ordered_items,
                    o.total AS total_bill,
                    o.delivery_address,
                    o.status AS order_status,
                    o.created_at AS order_time
                FROM customers c
                LEFT JOIN orders o
                    ON c.customer_id = o.customer_id
            """

            cur.execute(create_view_query)
            conn.commit()
            logger.info("Database initialized successfully.")

        except Exception as e:
            logger.error(f"Database initialization failed: {e}")
            conn.rollback()
            raise

        finally:
            cur.close()
            conn.close()

    # ==========================================
    # CUSTOMER MANAGEMENT
    # ==========================================

    def get_or_create_customer(self, phone: str) -> dict:
        """Get existing customer by phone or create a new customer."""
        if not phone:
            raise ValueError("Phone number is required.")

        phone = (
            phone.replace("+", "")
            .replace(" ", "")
            .replace("-", "")
            .strip()
        )

        if phone.startswith("0"):
            phone = "92" + phone[1:]

        conn = self._get_connection()
        cur = conn.cursor(dictionary=True)

        try:
            cur.execute(
                """
                SELECT customer_id, phone, created_at
                FROM customers
                WHERE phone = %s
                LIMIT 1
                """,
                (phone,),
            )
            customer = cur.fetchone()

            if customer:
                return customer

            cur.execute(
                """
                INSERT INTO customers (phone)
                VALUES (%s)
                """,
                (phone,),
            )
            conn.commit()

            customer_id = cur.lastrowid

            cur.execute(
                """
                SELECT customer_id, phone, created_at
                FROM customers
                WHERE customer_id = %s
                """,
                (customer_id,),
            )
            return cur.fetchone()

        except Exception as e:
            conn.rollback()
            logger.error(f"Error in get_or_create_customer: {e}")
            raise

        finally:
            cur.close()
            conn.close()

    # ==========================================
    # MESSAGES & OUTBOUND QUEUE
    # ==========================================

    def save_message(self, customer_id: int, role: str, content: str):
        """Saves incoming/outgoing conversation message."""
        conn = self._get_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO messages (customer_id, role, content) VALUES (%s, %s, %s)",
                (customer_id, role, content),
            )
            conn.commit()
        except Exception as e:
            logger.error(f"Error saving message: {e}")
            conn.rollback()
        finally:
            cur.close()
            conn.close()

    def get_chat_history(self, customer_id: int, limit: int = 10) -> list:
        """Fetches past conversation history."""
        conn = self._get_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT role, content FROM messages WHERE customer_id = %s ORDER BY id DESC LIMIT %s",
                (customer_id, limit),
            )
            records = cur.fetchall()
            return list(reversed(records))
        except Exception as e:
            logger.error(f"Error fetching chat history: {e}")
            return []
        finally:
            cur.close()
            conn.close()

    # def get_pending_outbound_messages(self) -> list:
    #     """Fetches pending outbound messages queued for sending."""
    #     conn = self._get_connection()
    #     cur = conn.cursor(dictionary=True)
    #     try:
    #         cur.execute(
    #             "SELECT * FROM outbound_messages WHERE status = 'pending' ORDER BY id ASC"
    #         )
    #         return cur.fetchall()
    #     except Exception as e:
    #         logger.error(f"Error fetching pending outbound messages: {e}")
    #         return []
    #     finally:
    #         cur.close()
    #         conn.close()
    
    
    def get_pending_outbound_messages(self, limit: int = 1) -> list:
        conn = self._get_connection()
        cur = conn.cursor(dictionary=True)
        
        try:
             cur.execute(
                 """
                 SELECT *
            FROM outbound_messages
            WHERE status = 'pending'
            ORDER BY id ASC
            LIMIT %s
            """,
            (limit,)
        )
             return cur.fetchall()

        except Exception as e:
             logger.error(f"Error fetching pending outbound messages: {e}")
             return []

        finally:
           cur.close()
           conn.close()
    
    def mark_outbound_sent(self,message_id: int,status: str = "sent"):
        
        conn = self._get_connection()
        cur = conn.cursor()
         
        try:
             cur.execute(
                  """
                   UPDATE outbound_messages
                   SET status = %s
                   WHERE id = %s
                   """,
                   (status, message_id)
             )
             
             conn.commit()
             
        except Exception as e:
            logger.error(f"Error updating outbound status: {e}")
            conn.rollback()
            
        finally:
            cur.close()
            conn.close()
            
        
         
    
    # ==========================================
    # ORDERS
    # ==========================================

    def save_order(
        self, customer_id: int, items, total: float, delivery_address: str | None = None
    ) -> int | None:
        """Saves order details to MySQL database."""
        conn = self._get_connection()
        cur = conn.cursor()
        try:
            items_str = (
                json.dumps(items)
                if isinstance(items, (dict, list))
                else str(items)
            )
            sql = """
                INSERT INTO orders (customer_id, items, total, delivery_address, status)
                VALUES (%s, %s, %s, %s, 'pending')
            """
            cur.execute(sql, (customer_id, items_str, total, delivery_address))
            conn.commit()
            return cur.lastrowid
        except Exception as e:
            logger.error(f"Failed to save order: {e}")
            conn.rollback()
            return None
        finally:
            cur.close()
            conn.close()


db = DatabaseManager()

if __name__ == "__main__":
    db.init_db()
    print("Database synced successfully!")