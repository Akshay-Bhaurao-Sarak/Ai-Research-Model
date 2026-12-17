(() => {
  const form = document.querySelector(".plant-query");
  const input = form.elements.q;
  const results = document.getElementById("search-results");
  const backButton = document.querySelector(".search-back");
  const sessionKey = "hirvagaar-memory-session";
  let sessionId = localStorage.getItem(sessionKey);
  if (!sessionId) {
    sessionId = crypto.randomUUID ? crypto.randomUUID() : `session-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    localStorage.setItem(sessionKey, sessionId);
  }
  let pending;
  let motion;

  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  };
  const httpsUrl = value => {
    try { const url = new URL(value); return url.protocol === "https:" ? url.href : ""; }
    catch { return ""; }
  };
  const imageUrl = value => value && (value.startsWith("/images/") || httpsUrl(value)) ? value : "";

  function addAnswer(container, answer) {
    if (!answer) return;
    const box = make("section", "local-assistant");
    box.append(make("p", "assistant-label", "AI answer"));
    const body = make("p", "assistant-copy", answer.replace(/\*\*(.*?)\*\*/g, "$1").replace(/^#{1,6}\s+/gm, ""));
    body.style.whiteSpace = "pre-wrap";
    box.append(body);
    container.append(box);
  }

  function addProductLink(parent, product) {
    if (!product?.slug) return;
    const link = make("a", "shop-result");
    link.href = `/listings/${encodeURIComponent(product.slug)}`;
    link.textContent = `View ${product.name || "product"} details${product.price != null ? ` · ₹${Number(product.price).toLocaleString("en-IN")}` : ""} ↗`;
    parent.append(link);
  }

  function addPlantCard(parent, plant) {
    if (!plant) return;
    const card = make("article", "plant-result");
    const identity = make("div", "plant-identity");
    const details = make("div", "plant-notes");
    identity.append(make("h2", "", plant.name || "Plant details"));
    const image = imageUrl(plant.wikimedia_thumb_url) || imageUrl(plant.shop_product?.image);
    if (image) {
      const img = make("img"); img.src = image; img.alt = plant.name || "Plant"; img.loading = "lazy";
      identity.append(img);
      const source = httpsUrl(plant.wikimedia_page_url);
      if (source) {
        const credit = make("p", "image-credit");
        const link = make("a", "", plant.wikimedia_credit || "Image source and license");
        link.href = source; link.target = "_blank"; link.rel = "noopener noreferrer";
        credit.append(link);
        if (plant.wikimedia_license) credit.append(document.createTextNode(` · ${plant.wikimedia_license}`));
        identity.append(credit);
      }
    }
    const type = [plant.entity_kind, plant.category, plant.group_name].filter(value => value && value !== "Unknown");
    if (type.length) details.append(make("p", "plant-category", type.join(" · ")));
    if (plant.description) details.append(make("p", "", plant.description));
    const facts = [
      ["Suitable soil", plant.soil && plant.soil.toLowerCase() !== "unknown" ? plant.soil : plant.qwen_suitable_soil, !plant.soil || plant.soil.toLowerCase() === "unknown"],
      ["Growing season", plant.qwen_growing_season, true],
      ["Height", plant.qwen_height_estimate, true],
      ["Soil pH", plant.qwen_soil_ph_class, true],
      ["Watering", plant.watering, false],
      ["Region", plant.region, false],
    ].filter(([, value]) => value && value !== "Unknown");
    if (facts.length) {
      const list = make("dl");
      for (const [label, value, estimated] of facts) {
        list.append(make("dt", "", label + (estimated ? " · estimate" : "")));
        list.append(make("dd", "", value));
      }
      details.append(list);
    }
    addProductDetails(details, plant.shop_product);
    card.append(identity, details);
    parent.append(card);
  }

  function addProductDetails(parent, product) {
    if (!product?.slug) return;
    const box = make("section", "shop-product-details");
    box.append(make("h3", "", "Shop product"));
    if (product.tagline) box.append(make("p", "", product.tagline));
    if (product.description) box.append(make("p", "", product.description));
    const facts = [
      ["Price", product.price != null ? `₹${Number(product.price).toLocaleString("en-IN")}` : ""],
      ["Watering", product.watering],
      ["Pot suitability", product.potSuitability],
      ["Care note", product.careNote],
    ].filter(([, value]) => value);
    if (facts.length) {
      const list = make("dl");
      for (const [label, value] of facts) { list.append(make("dt", "", label)); list.append(make("dd", "", value)); }
      box.append(list);
    }
    addProductLink(box, product);
    parent.append(box);
  }

  function addShopProduct(parent, product) {
    if (!product?.slug) return;
    const card = make("article", "plant-result shop-product-result");
    const identity = make("div", "plant-identity");
    const details = make("div", "plant-notes");
    identity.append(make("h2", "", product.name || "Shop product"));
    const image = imageUrl(product.image);
    if (image) { const img = make("img"); img.src = image; img.alt = product.name || "Plant"; img.loading = "lazy"; identity.append(img); }
    if (product.tagline) details.append(make("p", "", product.tagline));
    if (product.price != null) details.append(make("p", "product-price", `₹${Number(product.price).toLocaleString("en-IN")}`));
    if (product.description) details.append(make("p", "", product.description));
    for (const [label, value] of [["Watering", product.watering], ["Pot suitability", product.potSuitability], ["Care note", product.careNote]]) {
      if (value) details.append(make("p", "", `${label}: ${value}`));
    }
    addProductLink(details, product);
    card.append(identity, details);
    parent.append(card);
  }

  function render(payload) {
    results.replaceChildren();
    addAnswer(results, payload.answer || "The model returned no answer.");
    addPlantCard(results, payload.plant_card);
    const embeddedSlug = payload.plant_card?.shop_product?.slug;
    if (payload.shop_product?.slug !== embeddedSlug) addShopProduct(results, payload.shop_product);
  }

  backButton.addEventListener("click", () => {
    if (history.length > 1) history.back();
    else location.assign("/home");
  });

  async function display(url, push = true) {
    pending?.abort(); motion?.cancel();
    const query = url.searchParams.get("q")?.trim() || "";
    const opening = document.body.classList.contains("search-landing");
    const start = form.getBoundingClientRect().top;
    if (push && url.href !== location.href) history.pushState(null, "", url);
    input.value = query; input.blur();
    document.body.classList.toggle("search-landing", !query);
    document.body.classList.toggle("search-active", !!query);
    window.scrollTo({ top: 0, behavior: "instant" }); results.replaceChildren();
    if (!query) return;
    if (opening && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const offset = start - form.getBoundingClientRect().top;
      motion = form.animate([{ transform: `translateY(${offset}px)` }, { transform: "none" }], { duration: 400, easing: "cubic-bezier(.2,.75,.2,1)" });
    }
    const request = pending = new AbortController();
    results.setAttribute("aria-busy", "true"); results.textContent = "Asking the plant assistant…";
    try {
      const response = await fetch("/api/chat", {
        method: "POST", headers: { "content-type": "application/json" }, signal: request.signal,
        body: JSON.stringify({ question: query, session_id: sessionId }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "The plant assistant could not answer.");
      if (opening && motion) await motion.finished.catch(() => {});
      if (!request.signal.aborted) render(payload);
    } catch (error) {
      if (!request.signal.aborted) {
        const alert = document.createElement("p");
        alert.className = "search-error";
        alert.setAttribute("role", "alert");
        alert.textContent = error.message || "Search unavailable. Please try again.";
        results.replaceChildren(alert);
      }
    } finally {
      if (!request.signal.aborted) results.removeAttribute("aria-busy");
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const url = new URL(form.action, location.origin);
    const query = input.value.trim();
    if (query) url.searchParams.set("q", query);
    display(url);
  });
  results.addEventListener("click", event => {
    const link = event.target.closest("a[data-clear]");
    if (!link) return;
    event.preventDefault(); display(new URL(link.href));
  });
  window.addEventListener("popstate", () => display(new URL(location.href), false));
  if (new URLSearchParams(location.search).has("q")) display(new URL(location.href), false);
})();
