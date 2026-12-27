import { apiFetch, getToken, setToken, streamChat } from "/static/lib/api.js";

const state = {
  user: null,
  restaurants: [],
  selectedRestaurant: null,
  menu: [],
  cart: { items: [], total_inr: 0 },
  orders: [],
  rightTab: "cart",
  sessionId: "web_" + Math.random().toString(36).slice(2, 8),
  messages: [],
};

const $ = (id) => document.getElementById(id);

async function init() {
  bindEvents();
  if (!getToken()) {
    await quickTestToken();
  } else {
    try {
      state.user = await apiFetch("/api/auth/me");
    } catch (_) {
      await quickTestToken();
    }
  }
  await refreshAll();
  setInterval(refreshOrdersSilent, 5000);
}

async function quickTestToken() {
  const email = $("authEmail").value || "demo@example.com";
  const city = $("authCity").value || "Bengaluru";
  const res = await apiFetch("/api/auth/test-token", {
    method: "POST",
    body: JSON.stringify({ email, city, diet: "veg", allergens: [] }),
  });
  setToken(res.access_token);
  state.user = res.user;
}

async function refreshAll() {
  renderUserBadge();
  await Promise.all([loadRestaurants(), loadCart(), loadOrders()]);
}

function renderUserBadge() {
  if (!state.user) return;
  const al = state.user.allergens?.length ? ` | No: ${state.user.allergens.join(", ")}` : "";
  $("userBadge").textContent = `${state.user.email} (${state.user.diet.toUpperCase()} · ${state.user.city}${al})`;
}

async function loadRestaurants() {
  const city = $("cityFilter").value;
  const qs = city ? `?city=${encodeURIComponent(city)}` : "";
  state.restaurants = await apiFetch(`/api/restaurants${qs}`);
  state.selectedRestaurant = null;
  renderCatalog();
}

async function openMenu(restaurantId) {
  const data = await apiFetch(`/api/restaurants/${restaurantId}/menu`);
  state.selectedRestaurant = data.restaurant;
  state.menu = data.dishes;
  renderCatalog();
}

function renderCatalog() {
  const el = $("catalogPanel");
  if (state.selectedRestaurant) {
    const r = state.selectedRestaurant;
    el.innerHTML = `
      <button class="btn btn-secondary" id="backToRests" style="margin-bottom:10px;width:100%;">← Back to Restaurants</button>
      <div class="list-item">
        <div class="list-item-title"><span>${r.name}</span><span>★ ${r.rating}</span></div>
        <div class="list-item-sub">${r.cuisine} · ${r.estimated_delivery_minutes} mins · ${r.city}</div>
      </div>
      ${state.menu.map((d) => `
        <div class="list-item">
          <div class="list-item-title">
            <span>${d.name}</span>
            <span>₹${d.price}</span>
          </div>
          <div class="list-item-sub">
            <span class="badge badge-${d.veg_type === "veg" ? "veg" : "nonveg"}">${d.veg_type}</span>
            ${d.jain_friendly ? '<span class="badge badge-jain">Jain</span>' : ""}
            · Spice ${d.spice_level}/5 · ${d.prep_minutes}m
            ${d.allergens.length ? `· Allergens: ${d.allergens.join(", ")}` : ""}
          </div>
          <button class="btn" data-add-dish="${d.id}" style="margin-top:8px;width:100%;padding:5px;">Add to Cart</button>
        </div>
      `).join("")}
    `;
    $("backToRests").onclick = () => { state.selectedRestaurant = null; renderCatalog(); };
    el.querySelectorAll("[data-add-dish]").forEach((b) => {
      b.onclick = async () => {
        try {
          state.cart = await apiFetch("/api/cart/items", {
            method: "POST",
            body: JSON.stringify({ dish_id: b.dataset.addDish, quantity: 1, replace_cart: true }),
          });
          renderRightPanel();
        } catch (err) { alert(err.message); }
      };
    });
    return;
  }

  el.innerHTML = state.restaurants.map((r) => `
    <div class="list-item" style="cursor:pointer;" data-rest-id="${r.id}">
      <div class="list-item-title"><span>${r.name}</span><span>★ ${r.rating}</span></div>
      <div class="list-item-sub">${r.cuisine} · ~${r.estimated_delivery_minutes} mins · ${r.distance_km} km</div>
    </div>
  `).join("") || `<div class="list-item-sub">No open restaurants found.</div>`;

  el.querySelectorAll("[data-rest-id]").forEach((card) => {
    card.onclick = () => openMenu(card.dataset.restId);
  });
}

async function loadCart() {
  state.cart = await apiFetch("/api/cart");
  renderRightPanel();
}

async function loadOrders() {
  state.orders = await apiFetch("/api/orders");
  renderRightPanel();
}

async function refreshOrdersSilent() {
  if (!getToken()) return;
  try {
    state.orders = await apiFetch("/api/orders");
    if (state.rightTab === "orders") renderRightPanel();
  } catch (_) {}
}

function renderRightPanel() {
  const count = (state.cart.items || []).reduce((s, i) => s + i.quantity, 0);
  $("cartCountPill").textContent = `${count} items`;
  const el = $("rightPanel");

  if (state.rightTab === "cart") {
    if (!state.cart.items || state.cart.items.length === 0) {
      el.innerHTML = `<div class="list-item-sub">Your cart is empty. Ask Genie or pick a dish on the left.</div>`;
      return;
    }
    el.innerHTML = `
      <div class="list-item">
        <div class="list-item-title"><span>${state.cart.restaurant_name}</span><span>ETA ${state.cart.eta_minutes}m</span></div>
      </div>
      ${state.cart.items.map((i) => `
        <div class="list-item">
          <div class="list-item-title"><span>${i.quantity}x ${i.dish_name}</span><span>₹${i.line_total_inr}</span></div>
          <div style="display:flex;gap:6px;margin-top:6px;">
            <button class="btn btn-secondary" data-dec="${i.dish_id}" data-q="${i.quantity - 1}" style="padding:3px 10px;">-</button>
            <button class="btn btn-secondary" data-inc="${i.dish_id}" data-q="${i.quantity + 1}" style="padding:3px 10px;">+</button>
          </div>
        </div>
      `).join("")}
      <div class="list-item">
        <div class="list-item-sub">Subtotal: ₹${state.cart.subtotal_inr} · Delivery: ₹${state.cart.delivery_fee_inr}</div>
        <div class="list-item-title" style="margin-top:4px;"><span>Total</span><span>₹${state.cart.total_inr}</span></div>
        <div style="display:flex;gap:8px;margin-top:10px;">
          <button class="btn" id="previewPlaceBtn" style="flex:1;">Preview & Place Order</button>
          <button class="btn btn-secondary" id="clearCartBtn">Clear</button>
        </div>
      </div>
    `;
    el.querySelectorAll("[data-dec],[data-inc]").forEach((b) => {
      b.onclick = async () => {
        state.cart = await apiFetch(`/api/cart/items/${b.dataset.dec || b.dataset.inc}`, {
          method: "PATCH",
          body: JSON.stringify({ quantity: Number(b.dataset.q) }),
        });
        renderRightPanel();
      };
    });
    $("clearCartBtn").onclick = async () => {
      state.cart = await apiFetch("/api/cart", { method: "DELETE" });
      renderRightPanel();
    };
    $("previewPlaceBtn").onclick = async () => {
      try {
        const prev = await apiFetch("/api/orders/preview", { method: "POST" });
        let hv = false;
        if (prev.requires_high_value_confirm) {
          hv = confirm(`High-value order: ₹${prev.total_inr} exceeds ₹${prev.high_value_threshold_inr}. Confirm?`);
          if (!hv) return;
        } else if (!confirm(`Place order for ₹${prev.total_inr} (ETA ${prev.eta_minutes} mins)?`)) {
          return;
        }
        await apiFetch("/api/orders", {
          method: "POST",
          body: JSON.stringify({ confirmation_id: prev.confirmation_id, high_value_confirmed: hv }),
        });
        state.rightTab = "orders";
        document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === "orders"));
        await Promise.all([loadCart(), loadOrders()]);
      } catch (err) { alert(err.message); }
    };
    return;
  }

  el.innerHTML = state.orders.map((o) => `
    <div class="list-item">
      <div class="list-item-title"><span>${o.order_id}</span><span class="badge badge-jain">${o.status}</span></div>
      <div class="list-item-sub">${o.restaurant_name} · ₹${o.total_inr} · ETA ${o.eta_minutes}m</div>
      <div class="list-item-sub" style="margin-top:6px;">
        ${o.events.map((e) => `• <b>${e.status}</b>: ${e.message}`).join("<br/>")}
      </div>
      ${(o.status === "placed" || o.status === "confirmed")
        ? `<button class="btn btn-danger" data-cancel-ord="${o.order_id}" style="margin-top:8px;padding:4px 10px;">Cancel Order</button>`
        : ""}
    </div>
  `).join("") || `<div class="list-item-sub">No orders placed yet.</div>`;

  el.querySelectorAll("[data-cancel-ord]").forEach((b) => {
    b.onclick = async () => {
      await apiFetch(`/api/orders/${b.dataset.cancelOrd}/cancel`, { method: "POST" });
      await loadOrders();
    };
  });
}

function renderChat() {
  const box = $("chatMessages");
  box.innerHTML = state.messages.map((m) => `
    <div class="msg ${m.role}">
      <div>${m.text}</div>
      ${m.traces && m.traces.length ? `
        <details class="trace-box">
          <summary>Tool traces (${m.traces.length})</summary>
          ${m.traces.map((t) => `<div class="trace-item"><b>${t.tool}</b>(${JSON.stringify(t.arguments)}) → ${t.is_error ? "ERROR" : "OK"} (${t.duration_ms}ms)</div>`).join("")}
        </details>` : ""}
      ${m.needsConfirmation ? `
        <div style="margin-top:8px;display:flex;gap:8px;">
          <button class="btn" data-confirm-msg="yes, confirm order">Confirm Order</button>
        </div>` : ""}
    </div>
  `).join("");
  box.scrollTop = box.scrollHeight;
  box.querySelectorAll("[data-confirm-msg]").forEach((b) => {
    b.onclick = () => sendChat(b.dataset.confirmMsg);
  });
}

async function sendChat(text) {
  state.messages.push({ role: "user", text, traces: [] });
  const modelMsg = { role: "model", text: "", traces: [], needsConfirmation: false };
  state.messages.push(modelMsg);
  renderChat();

  await streamChat(text, state.sessionId, (ev, data) => {
    if (ev === "tool_trace") modelMsg.traces.push(data);
    else if (ev === "token") modelMsg.text += data.text;
    else if (ev === "done") modelMsg.needsConfirmation = data.needs_confirmation;
    renderChat();
  });
  await Promise.all([loadCart(), loadOrders()]);
}

function bindEvents() {
  $("cityFilter").onchange = loadRestaurants;
  $("chatForm").onsubmit = (e) => {
    e.preventDefault();
    const v = $("chatInput").value.trim();
    if (!v) return;
    $("chatInput").value = "";
    sendChat(v);
  };
  $("clearChatBtn").onclick = () => {
    state.sessionId = "web_" + Math.random().toString(36).slice(2, 8);
    state.messages = [];
    renderChat();
  };
  document.querySelectorAll(".tab").forEach((t) => {
    t.onclick = () => {
      state.rightTab = t.dataset.tab;
      document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
      renderRightPanel();
    };
  });
  $("authBtn").onclick = () => $("authModal").classList.add("open");
  $("closeAuth").onclick = () => $("authModal").classList.remove("open");
  $("doTestToken").onclick = async () => { await quickTestToken(); $("authModal").classList.remove("open"); await refreshAll(); };
  $("doLogin").onclick = async () => {
    try {
      const res = await apiFetch("/api/auth/login", { method: "POST", body: JSON.stringify({ email: $("authEmail").value, password: $("authPassword").value }) });
      setToken(res.access_token); state.user = res.user; $("authModal").classList.remove("open"); await refreshAll();
    } catch (e) { alert(e.message); }
  };
  $("doRegister").onclick = async () => {
    try {
      const res = await apiFetch("/api/auth/register", { method: "POST", body: JSON.stringify({ email: $("authEmail").value, name: "Twiggy User", password: $("authPassword").value, city: $("authCity").value }) });
      setToken(res.access_token); state.user = res.user; $("authModal").classList.remove("open"); await refreshAll();
    } catch (e) { alert(e.message); }
  };
  $("profileBtn").onclick = () => {
    if (state.user) {
      $("profDiet").value = state.user.diet;
      $("profAllergens").value = (state.user.allergens || []).join(", ");
      $("profCity").value = state.user.city;
      $("profAddress").value = state.user.address;
      $("profBudget").value = state.user.budget || "";
    }
    $("profileModal").classList.add("open");
  };
  $("closeProfile").onclick = () => $("profileModal").classList.remove("open");
  $("saveProfile").onclick = async () => {
    const allergens = $("profAllergens").value.split(",").map((s) => s.trim()).filter(Boolean);
    const budget = $("profBudget").value ? Number($("profBudget").value) : null;
    state.user = await apiFetch("/api/auth/profile", {
      method: "PUT",
      body: JSON.stringify({ diet: $("profDiet").value, allergens, city: $("profCity").value, address: $("profAddress").value, budget }),
    });
    $("profileModal").classList.remove("open");
    await refreshAll();
  };
}

init();
