const cartCount = document.querySelector("#cart-count");
const cartButton = document.querySelector("#cart-button");
const toast = document.querySelector("#toast");
const productCards = [...document.querySelectorAll(".catalog-card")];
const filterButtons = [...document.querySelectorAll(".filter-chip")];
const searchInput = document.querySelector("#plant-search");
const emptyState = document.querySelector("#empty-state");

const key = "hirvagaar-cart";
const purchases = [...document.querySelectorAll(".purchase")];
function readBag() {
  try {
    const items = JSON.parse(localStorage.getItem(key) || "[]");
    if (Array.isArray(items)) return items.filter(item => item && Number.isInteger(item.quantity) && item.quantity > 0);
  } catch {}
  return [];
}

function updateCart() {
  const cart = readBag();
  const count = cart.reduce((sum, item) => sum + item.quantity, 0);
  cartCount.textContent = count;
  cartCount.hidden = count === 0;
  cartButton.setAttribute("aria-label", `Shopping bag, ${count} items`);
  for (const group of purchases) {
    const quantity = cart.find(i => i.id === group.dataset.id)?.quantity || 0;
    group.querySelector("output").textContent = quantity;
    group.querySelector('[data-step="-1"]').disabled = !quantity;
    group.querySelector('[data-step="1"]').disabled = quantity >= 99;
  }
}
window.addEventListener("storage", updateCart);
window.addEventListener("pageshow", updateCart);
const menuToggle = document.querySelector(".menu-toggle");
const menuNav = document.querySelector("#main-nav");
menuToggle.onclick = () => menuToggle.setAttribute("aria-expanded", menuNav.classList.toggle("expanded"));

const carousel = document.querySelector(".hero-carousel");
if (carousel) {
  const slides = [...carousel.querySelectorAll(".hero-scene")];
  let selected = 0;
  function slide(delta) {
    selected = (selected + delta + slides.length) % slides.length;
    slides.forEach((slide, index) => { slide.hidden = selected !== index; });
  }
  carousel.querySelectorAll("button").forEach((button, i) => button.onclick = () => slide(i ? 1 : -1));
  carousel.onkeydown = event => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      slide(event.key === "ArrowLeft" ? -1 : 1);
    }
  };
}

let toastTimeout;
function showToast(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add("is-visible");
  window.clearTimeout(toastTimeout);
  toastTimeout = window.setTimeout(() => toast.classList.remove("is-visible"), 2400);
}

for (const group of purchases) {
  group.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const { id, name, image, price } = group.dataset;
    const cart = readBag();
    const item = cart.find(i => i.id === id || (!i.id && i.name === name && i.price === Number(price)));
    const quantity = (item?.quantity || 0) + Number(button.dataset.step || 1);
    if (quantity > 99 || (!item && cart.length >= 50)) return showToast("Your bag holds up to 50 varieties and 99 of each.");
    if (quantity < 1) {
      if (item) cart.splice(cart.indexOf(item), 1);
    } else {
      const product = { id, title: name, image, price: Number(price), quantity };
      if (item) Object.assign(item, product);
      else cart.push(product);
    }
    localStorage.setItem(key, JSON.stringify(cart));
    updateCart();
    showToast(quantity ? `${name} · ${quantity} in your bag` : `${name} removed`);
  });
}

let activeFilter = "all";
function filterProducts() {
  if (!searchInput || !emptyState) return;
  const query = searchInput.value.trim().toLowerCase();
  let visibleCount = 0;
  productCards.forEach((card) => {
    const matchesFilter = activeFilter === "all"
      || card.dataset.category.split(" ").includes(activeFilter)
      || (activeFilter === "edible" && card.dataset.edible === "true");
    const matchesSearch = `${card.dataset.name} ${card.textContent}`.toLowerCase().includes(query);
    const visible = matchesFilter && matchesSearch;
    card.hidden = !visible;
    if (visible) visibleCount += 1;
  });
  document.querySelector("#library-link").href = "/ai-model-search?q=" + encodeURIComponent(query);
  emptyState.hidden = visibleCount > 0;
}

filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    activeFilter = button.dataset.filter;
    filterButtons.forEach((chip) => {
      const selected = chip === button;
      chip.classList.toggle("is-active", selected);
      chip.setAttribute("aria-pressed", String(selected));
    });
    filterProducts();
  });
});
if (searchInput) {
  searchInput.addEventListener("input", filterProducts);
  const category = new URLSearchParams(location.search).get("category");
  filterButtons.find(chip => chip.dataset.filter === category)?.click();
}

const newsletterForm = document.querySelector("#newsletter-form");
if (newsletterForm) {
  newsletterForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const email = document.querySelector("#newsletter-email");
    const feedback = document.querySelector("#newsletter-feedback");
    feedback.textContent = `You're on the list — see you in your inbox, ${email.value.trim()} ✳`;
    email.value = "";
  });
}

updateCart();

for (const photo of document.querySelectorAll("[data-plant-photo]")) {
  const fallback = () => {
    photo.hidden = true;
    photo.nextElementSibling.hidden = false;
  };
  photo.addEventListener("error", fallback);
  if (photo.complete && !photo.naturalWidth) fallback();
}
