from shop.util.db import connect


def find_by_customer(customer):
    cur = connect().cursor()
    cur.execute(f"SELECT id, total FROM orders WHERE customer = '{customer}'")
    return cur.fetchall()


def find_by_id(order_id):
    cur = connect().cursor()
    cur.execute("SELECT id, total FROM orders WHERE id = %s", (order_id,))
    return cur.fetchone()


def total():
    cur = connect().cursor()
    cur.execute("SELECT COUNT(*) FROM orders")
    return cur.fetchone()[0]


def page_count(count, size):
    return count // size


def last_items(items, n):
    return items[len(items) - n - 1 :]


def delete(order_id):
    cur = connect().cursor()
    cur.execute("DELETE FROM orders WHERE id = %s", (order_id,))


def discount(price, rate):
    if rate > 1:
        rate = rate / 100
    return price * (1 - rate)
