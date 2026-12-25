const BOT_USERNAME = "the_iceforce_bot";

let cart = [];
const cards = document.querySelectorAll(".product-card");
const filterBtns = document.querySelectorAll(".filter-btn");

filterBtns.forEach(function (btn) {
  btn.onclick = function () {
    filterBtns.forEach(function (b) {
      b.classList.remove("active");
    });
    btn.classList.add("active");
    const f = btn.dataset.filter;
    cards.forEach(function (c) {
      c.style.display =
        (f === "top" ? c.dataset.top === "true" : c.dataset.category === f)
          ? "flex"
          : "none";
    });
  };
});

function addToCart(title, price) {
  cart.push({ title: title, price: price });
  updateCart();
}

function removeFromCart(index) {
  cart.splice(index, 1);
  updateCart();
}

function updateCart() {
  document.getElementById("cartCount").textContent = cart.length;
  const box = document.getElementById("cartItems");

  if (cart.length === 0) {
    box.innerHTML = '<p class="empty-cart">Корзина пока пуста</p>';
    document.getElementById("cartTotal").textContent = "0 ₽";
    return;
  }

  let sum = 0;
  box.innerHTML = cart
    .map(function (item, i) {
      sum += item.price;
      return (
        '<div class="cart-item">' +
          "<div>" +
            '<div class="cart-item-title">' + item.title + "</div>" +
            '<div class="cart-item-price">' + item.price.toLocaleString("ru-RU") + " ₽</div>" +
          "</div>" +
          '<button class="remove-item" onclick="removeFromCart(' + i + ')">Удалить</button>' +
        "</div>"
      );
    })
    .join("");

  document.getElementById("cartTotal").textContent = sum.toLocaleString("ru-RU") + " ₽";
}

document.getElementById("openCartBtn").onclick = function () {
  document.getElementById("cartModal").classList.add("open");
};

document.getElementById("closeCartBtn").onclick = function () {
  document.getElementById("cartModal").classList.remove("open");
};

function getDeliveryDate() {
  const date = new Date();
  date.setDate(date.getDate() + 3);
  return date.toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

document.getElementById("checkoutBtn").onclick = async function () {
  if (cart.length === 0) {
    alert("Корзина пуста!");
    return;
  }

  const totalSum = cart.reduce((acc, item) => acc + item.price, 0).toLocaleString("ru-RU") + " ₽";
  const deliveryDate = getDeliveryDate();
  const itemsText = cart
    .map((item, i) => `${i + 1}. ${item.title} — ${item.price.toLocaleString("ru-RU")} ₽`)
    .join("\n");

  const btn = document.getElementById("checkoutBtn");
  const oldText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Переход в Telegram...";

  try {
    const response = await fetch("http:\u002F\u002Flocalhost:8080\u002Fcreate-order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: itemsText,
        total_sum: totalSum,
        delivery_date: deliveryDate,
      }),
    });

    if (response.ok) {
      const data = await response.json();
      cart.length = 0;
      updateCart();
      document.getElementById("cartModal").classList.remove("open");

      const tgUrl = "https:\u002F\u002Ft.me\u002F" + BOT_USERNAME + "?start=order_" + data.code;
      window.open(tgUrl, "_blank");
    } else {
      alert("Не удалось передать заказ в бота. Проверьте, запущен ли bot.py.");
    }
  } catch (e) {
    console.error(e);
    alert("Бот сейчас не запущен в терминале VS Code! Запустите bot.py и попробуйте снова.");
  } finally {
    btn.disabled = false;
    btn.textContent = oldText;
  }
};
