import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import * as api from "../services/api";
import { useAuthStore } from "../store/useAuthStore";
import { useCartStore } from "../store/useCartStore";
import { useChatStore } from "../store/useChatStore";
import { LoginPage } from "../pages/LoginPage";
import { SignupPage } from "../pages/SignupPage";
import { ProfilePage } from "../pages/ProfilePage";
import { RestaurantsPage } from "../pages/RestaurantsPage";
import { RestaurantMenuPage } from "../pages/RestaurantMenuPage";
import { ChatPage } from "../pages/ChatPage";
import { CheckoutPage } from "../pages/CheckoutPage";
import { OrderDetailPage } from "../pages/OrderDetailPage";
import { ProtectedRoute } from "../components/ProtectedRoute";
import { CartDrawer } from "../components/CartDrawer";
import type {
  CartResponse,
  OrderPreviewResponse,
  OrderResponse,
  ProfileResponse,
  RestaurantResponse,
} from "../types/api";

const MOCK_USER = {
  id: "user-1",
  email: "priya@example.com",
  full_name: "Priya Sharma",
  is_active: true,
  created_at: "2026-12-22T10:00:00Z",
};

const MOCK_PROFILE: ProfileResponse = {
  id: "prof-1",
  user_id: "user-1",
  diet: "veg",
  allergens: ["peanut"],
  city: "Bengaluru",
  default_budget: 500,
  delivery_address: "42 MG Road, Bengaluru",
  delivery_lat: 12.9756,
  delivery_lng: 77.6066,
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
};

const MOCK_RESTAURANT: RestaurantResponse = {
  id: "R001",
  name: "Chaat Hub 1",
  city: "Bengaluru",
  cuisine: "South Indian",
  description: "South Indian favourites in Bengaluru, cooked fresh.",
  lat: 13.04221,
  lng: 77.61355,
  rating: 4.7,
  open_hours: "10:00-23:00",
  is_open: true,
  price_band: 2,
};

const MOCK_CART: CartResponse = {
  id: "cart-1",
  user_id: "user-1",
  restaurant_id: "R001",
  restaurant_name: "Chaat Hub 1",
  restaurant_is_open: true,
  status: "active",
  items: [
    {
      id: "item-1",
      dish_id: "D0001",
      dish_name: "Mysore Masala Dosa",
      veg_type: "veg",
      jain_friendly: false,
      spice_level: 4,
      allergens: [],
      prep_minutes: 10,
      quantity: 2,
      unit_price: 343,
      line_total: 686,
    },
  ],
  item_count: 2,
  subtotal: 686,
  total_amount: 686,
  eta: {
    restaurant_id: "R001",
    coordinates_available: true,
    prep_minutes: 10,
    prep_minutes_basis: "cart_max_prep",
    distance_km: 7.45,
    travel_minutes: 23,
    estimated_eta_minutes: 33,
    note: null,
  },
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
};

beforeEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
  useAuthStore.setState({
    token: null,
    user: null,
    profile: null,
    isInitialized: true,
    isLoading: false,
    error: null,
  });
  useCartStore.setState({ cart: null, isLoading: false, error: null });
  useChatStore.setState({
    conversationId: null,
    messages: [],
    isSending: false,
    error: null,
    requiresConfirmation: false,
    confirmationId: null,
    requiresHighValueConfirmation: false,
  });
});

describe("Twiggy Genie Frontend (Phase 7)", () => {
  it("1. supports login validation, error handling, and signup flow", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "login").mockRejectedValueOnce(new Error("Invalid email or password."));
    vi.spyOn(api, "signup").mockResolvedValueOnce({
      access_token: "jwt-token",
      token_type: "bearer",
      expires_in: 3600,
      user: MOCK_USER,
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue(MOCK_PROFILE);

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/profile" element={<div>Profile Destination</div>} />
        </Routes>
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText(/valid email/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/email address/i), "priya@example.com");
    await user.type(screen.getByLabelText(/password/i), "wrongpass");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid email or password/i);

    await user.click(screen.getByRole("link", { name: /create one/i }));
    await user.type(screen.getByLabelText(/full name/i), "Priya Sharma");
    await user.type(screen.getByLabelText(/email address/i), "priya@example.com");
    await user.type(screen.getByLabelText(/password/i), "StrongPass123!");
    await user.click(screen.getByRole("button", { name: /create account/i }));

    expect(await screen.findByText("Profile Destination")).toBeInTheDocument();
    expect(useAuthStore.getState().token).toBe("jwt-token");
  });

  it("2. redirects unauthenticated users from protected routes to /login", () => {
    render(
      <MemoryRouter initialEntries={["/orders"]}>
        <Routes>
          <Route path="/login" element={<div>Login Screen</div>} />
          <Route
            path="/orders"
            element={
              <ProtectedRoute>
                <div>Private Orders</div>
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText("Login Screen")).toBeInTheDocument();
    expect(screen.queryByText("Private Orders")).not.toBeInTheDocument();
  });

  it("3. loads and updates user profile preferences", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ token: "jwt", user: MOCK_USER, profile: MOCK_PROFILE });
    vi.spyOn(api, "fetchProfile").mockResolvedValueOnce(MOCK_PROFILE);
    const patchSpy = vi.spyOn(api, "patchProfile").mockResolvedValueOnce({
      ...MOCK_PROFILE,
      diet: "jain",
      allergens: ["peanut", "dairy"],
      default_budget: 750,
    });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Priya Sharma")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/diet preference/i), "jain");
    await user.click(screen.getByRole("button", { name: /^dairy$/i }));
    const budgetInput = screen.getByLabelText(/default budget/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "750");
    await user.click(screen.getByRole("button", { name: /save profile/i }));

    expect(await screen.findByText(/profile preferences saved/i)).toBeInTheDocument();
    expect(patchSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        diet: "jain",
        allergens: ["peanut", "dairy"],
        default_budget: 750,
      })
    );
  });

  it("4. searches and filters restaurants", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ token: "jwt", user: MOCK_USER, profile: MOCK_PROFILE });
    const listSpy = vi.spyOn(api, "fetchRestaurants").mockResolvedValue({
      total: 1,
      limit: 120,
      offset: 0,
      items: [MOCK_RESTAURANT],
    });
    vi.spyOn(api, "fetchRestaurantEta").mockResolvedValue({
      restaurant_id: "R001",
      coordinates_available: true,
      prep_minutes: 15,
      prep_minutes_basis: "restaurant_avg",
      distance_km: 7.45,
      travel_minutes: 23,
      estimated_eta_minutes: 38,
      note: null,
    });

    render(
      <MemoryRouter>
        <RestaurantsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Chaat Hub 1")).toBeInTheDocument();
    expect(await screen.findByText("38 min")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText(/search by restaurant name/i), "Chaat");
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ search: "Chaat", city: "Bengaluru" })
      );
    });
  });

  it("5 & 6. loads menu, adds dish to cart, and displays restriction errors", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchRestaurant").mockResolvedValueOnce(MOCK_RESTAURANT);
    vi.spyOn(api, "fetchRestaurantEta").mockResolvedValueOnce({
      restaurant_id: "R001",
      coordinates_available: true,
      prep_minutes: 15,
      prep_minutes_basis: "restaurant_avg",
      distance_km: 5,
      travel_minutes: 15,
      estimated_eta_minutes: 30,
      note: null,
    });
    vi.spyOn(api, "fetchMenu").mockResolvedValue({
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      is_open: true,
      total: 2,
      limit: 100,
      offset: 0,
      items: [
        {
          id: "D0001",
          restaurant_id: "R001",
          name: "Mysore Masala Dosa",
          veg_type: "veg",
          jain_friendly: false,
          spice_level: 4,
          allergens: [],
          price: 343,
          prep_minutes: 10,
          rating: 4.1,
        },
        {
          id: "D0010",
          restaurant_id: "R001",
          name: "Lemon Rice",
          veg_type: "veg",
          jain_friendly: true,
          spice_level: 2,
          allergens: ["peanut"],
          price: 228,
          prep_minutes: 25,
          rating: 3.9,
        },
      ],
    });
    vi.spyOn(api, "addCartItem")
      .mockResolvedValueOnce(MOCK_CART)
      .mockRejectedValueOnce(new Error("Dish contains restricted allergen(s): peanut."));

    render(
      <MemoryRouter initialEntries={["/restaurants/R001"]}>
        <Routes>
          <Route path="/restaurants/:restaurantId" element={<RestaurantMenuPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Mysore Masala Dosa")).toBeInTheDocument();
    const addButtons = screen.getAllByRole("button", { name: /add to cart/i });
    await user.click(addButtons[0]);
    expect(await screen.findByText(/added mysore masala dosa/i)).toBeInTheDocument();

    await user.click(addButtons[1]);
    expect(await screen.findByRole("alert")).toHaveTextContent(/peanut/i);
  });

  it("7. updates cart quantities and removes items via backend store", async () => {
    const user = userEvent.setup();
    useCartStore.setState({ cart: MOCK_CART });
    const updateSpy = vi.spyOn(api, "updateCartItem").mockResolvedValueOnce({
      ...MOCK_CART,
      item_count: 3,
      subtotal: 1029,
      total_amount: 1029,
      items: [{ ...MOCK_CART.items[0], quantity: 3, line_total: 1029 }],
    });
    const removeSpy = vi.spyOn(api, "removeCartItem").mockResolvedValueOnce({
      ...MOCK_CART,
      restaurant_id: null,
      restaurant_name: null,
      items: [],
      item_count: 0,
      subtotal: 0,
      total_amount: 0,
      eta: null,
    });

    render(
      <MemoryRouter>
        <CartDrawer isOpen={true} onClose={() => undefined} />
      </MemoryRouter>
    );

    expect(screen.getAllByText("₹686")).toHaveLength(3);
    await user.click(screen.getByRole("button", { name: /increase quantity/i }));
    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("item-1", 3));
    expect(await screen.findAllByText("₹1,029")).toHaveLength(3);

    await user.click(screen.getByRole("button", { name: /remove mysore masala dosa/i }));
    await waitFor(() => expect(removeSpy).toHaveBeenCalledWith("item-1"));
    expect(await screen.findByText(/your cart is empty/i)).toBeInTheDocument();
  });

  it("8 & 9. handles AI Genie chat streaming events and displays tool activity", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ token: "jwt", user: MOCK_USER, profile: MOCK_PROFILE });
    vi.spyOn(api, "fetchCart").mockResolvedValue(MOCK_CART);

    const sseBody = [
      'event: meta\ndata: {"conversation_id":"c-1","requires_confirmation":true,"confirmation_id":"conf-1","requires_high_value_confirmation":false,"guardrail_events":["Enforced profile diet: veg"]}\n\n',
      'event: tool_call\ndata: {"tool_name":"search_restaurants","arguments":{"city":"Bengaluru"},"status":"ok","error_code":null}\n\n',
      'event: token\ndata: {"text":"Found Chaat Hub 1 "}\n\n',
      'event: token\ndata: {"text":"matching your veg profile."}\n\n',
      'event: done\ndata: {"conversation_id":"c-1","reply":"Found Chaat Hub 1 matching your veg profile.","tool_calls":[{"tool_name":"search_restaurants","arguments":{"city":"Bengaluru"},"status":"ok","error_code":null}],"requires_confirmation":true,"confirmation_id":"conf-1","requires_high_value_confirmation":false,"guardrail_events":["Enforced profile diet: veg"]}\n\n',
    ].join("");

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(sseBody));
        controller.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } })
    );

    render(
      <MemoryRouter>
        <ChatPage />
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText(/message twiggy genie/i), "Find veg restaurants");
    await user.click(screen.getByRole("button", { name: /send message/i }));

    expect(await screen.findByText(/found chaat hub 1 matching your veg profile/i)).toBeInTheDocument();
    expect(screen.getByText("Searching restaurants")).toBeInTheDocument();
    expect(screen.getByText(/enforced profile diet: veg/i)).toBeInTheDocument();
    expect(screen.getByText(/explicit confirmation required/i)).toBeInTheDocument();
  });

  it("10. requires explicit confirmation AND extra approval above ₹2,000 on checkout", async () => {
    const user = userEvent.setup();
    const highValuePreview: OrderPreviewResponse = {
      confirmation_id: "conf-hv",
      confirmation_status: "pending",
      expires_at: "2026-12-22T15:00:00Z",
      cart_id: "cart-1",
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      items: [
        {
          dish_id: "D0001",
          dish_name: "Mysore Masala Dosa",
          quantity: 7,
          unit_price: 343,
          line_total: 2401,
        },
      ],
      item_count: 7,
      subtotal: 2401,
      total_amount: 2401,
      delivery_address: "42 MG Road, Bengaluru",
      delivery_lat: 12.9756,
      delivery_lng: 77.6066,
      eta: MOCK_CART.eta,
      requires_high_value_confirmation: true,
      high_value_threshold: 2000,
    };
    vi.spyOn(api, "createOrderPreview").mockResolvedValueOnce(highValuePreview);
    const hvConfirmSpy = vi.spyOn(api, "confirmHighValueOrder").mockResolvedValueOnce({
      confirmation_id: "conf-hv",
      high_value_confirmation_id: "hv-conf-1",
      confirmation_status: "pending",
      quoted_total: 2401,
      high_value_threshold: 2000,
      expires_at: "2026-12-22T15:00:00Z",
    });
    const placeSpy = vi.spyOn(api, "placeOrder").mockResolvedValueOnce({
      id: "ord-1",
      user_id: "user-1",
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      cart_id: "cart-1",
      status: "PLACED",
      total_amount: 2401,
      delivery_address: "42 MG Road, Bengaluru",
      delivery_lat: 12.9756,
      delivery_lng: 77.6066,
      estimated_eta_minutes: 33,
      notes: null,
      cancellation_reason: null,
      is_cancellable: true,
      items: [
        {
          id: "oi-1",
          dish_id: "D0001",
          dish_name_snapshot: "Mysore Masala Dosa",
          quantity: 7,
          unit_price: 343,
          line_total: 2401,
        },
      ],
      timestamps: {
        placed_at: "2026-12-22T14:00:00Z",
        accepted_at: null,
        preparing_at: null,
        out_for_delivery_at: null,
        delivered_at: null,
        cancelled_at: null,
      },
      created_at: "2026-12-22T14:00:00Z",
      updated_at: "2026-12-22T14:00:00Z",
    });
    vi.spyOn(api, "fetchCart").mockResolvedValueOnce({
      ...MOCK_CART,
      items: [],
      item_count: 0,
      subtotal: 0,
      total_amount: 0,
      restaurant_id: null,
      restaurant_name: null,
    });

    useChatStore.setState({
      conversationId: "conv-keep",
      messages: [
        {
          id: "m-1",
          role: "user",
          content: "Preview my order.",
          toolCalls: [],
          guardrailEvents: [],
          timestamp: "2026-12-22T14:00:00Z",
        },
      ],
      requiresConfirmation: true,
      confirmationId: "conf-hv",
      requiresHighValueConfirmation: true,
    });

    render(
      <MemoryRouter initialEntries={["/checkout"]}>
        <Routes>
          <Route path="/checkout" element={<CheckoutPage />} />
          <Route path="/orders/:orderId" element={<div>Order Tracking View</div>} />
        </Routes>
      </MemoryRouter>
    );

    const placeBtn = await screen.findByRole("button", { name: /place order/i });
    expect(placeBtn).toBeDisabled();
    expect(screen.getByText(/high-value order protection/i)).toBeInTheDocument();

    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(2);
    await user.click(checkboxes[0]);
    expect(placeBtn).toBeDisabled(); // Still disabled without 2nd approval!

    await user.click(checkboxes[1]);
    expect(placeBtn).toBeEnabled();
    await user.click(placeBtn);

    await waitFor(() => expect(hvConfirmSpy).toHaveBeenCalledWith("conf-hv"));
    await waitFor(() => expect(placeSpy).toHaveBeenCalledWith("conf-hv", "", "hv-conf-1"));
    expect(await screen.findByText("Order Tracking View")).toBeInTheDocument();
    // Transcript preserved while stale pending confirmation is cleared
    expect(useChatStore.getState().messages).toHaveLength(1);
    expect(useChatStore.getState().conversationId).toBe("conv-keep");
    expect(useChatStore.getState().requiresConfirmation).toBe(false);
    expect(useChatStore.getState().confirmationId).toBeNull();
    expect(useChatStore.getState().requiresHighValueConfirmation).toBe(false);
  });

  it("11 & 12. renders order tracking lifecycle, cancellation, and error states", async () => {
    const user = userEvent.setup();
    const placedOrder: OrderResponse = {
      id: "ord-42",
      user_id: "user-1",
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      cart_id: "cart-1",
      status: "PLACED",
      total_amount: 686,
      delivery_address: "42 MG Road, Bengaluru",
      delivery_lat: 12.9756,
      delivery_lng: 77.6066,
      estimated_eta_minutes: 33,
      notes: null,
      cancellation_reason: null,
      is_cancellable: true,
      items: [
        {
          id: "oi-1",
          dish_id: "D0001",
          dish_name_snapshot: "Mysore Masala Dosa",
          quantity: 2,
          unit_price: 343,
          line_total: 686,
        },
      ],
      timestamps: {
        placed_at: "2026-12-22T14:00:00Z",
        accepted_at: null,
        preparing_at: null,
        out_for_delivery_at: null,
        delivered_at: null,
        cancelled_at: null,
      },
      created_at: "2026-12-22T14:00:00Z",
      updated_at: "2026-12-22T14:00:00Z",
    };

    vi.spyOn(api, "fetchOrder").mockResolvedValueOnce(placedOrder);
    const cancelSpy = vi.spyOn(api, "cancelOrder").mockResolvedValueOnce({
      ...placedOrder,
      status: "CANCELLED",
      is_cancellable: false,
      cancellation_reason: "Changed mind",
      timestamps: { ...placedOrder.timestamps, cancelled_at: "2026-12-22T14:05:00Z" },
    });

    render(
      <MemoryRouter initialEntries={["/orders/ord-42"]}>
        <Routes>
          <Route path="/orders/:orderId" element={<OrderDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText(/order id: ord-42/i)).toBeInTheDocument();
    expect(screen.getByText("Out for Delivery")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /cancel order/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /cancel order/i }));
    await user.type(screen.getByLabelText(/cancellation reason/i), "Changed mind");
    await user.click(screen.getByRole("button", { name: /confirm cancellation/i }));

    await waitFor(() => expect(cancelSpy).toHaveBeenCalledWith("ord-42", "Changed mind"));
    expect(await screen.findByText(/reason: changed mind/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /cancel order/i })).not.toBeInTheDocument();
  });

  it("13. clears cart and chat state on logout so User B never sees User A data", async () => {
    useAuthStore.setState({ token: "jwt-a", user: MOCK_USER, profile: MOCK_PROFILE });
    useCartStore.setState({ cart: MOCK_CART });
    useChatStore.setState({
      conversationId: "conv-user-a",
      messages: [
        {
          id: "msg-a",
          role: "user",
          content: "User A private chat message",
          toolCalls: [],
          guardrailEvents: [],
          timestamp: "2026-12-22T10:00:00Z",
        },
      ],
      requiresConfirmation: true,
      confirmationId: "conf-a",
      requiresHighValueConfirmation: true,
    });

    useAuthStore.getState().logout();

    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().profile).toBeNull();
    expect(useCartStore.getState().cart).toBeNull();
    expect(useChatStore.getState().conversationId).toBeNull();
    expect(useChatStore.getState().messages).toEqual([]);
    expect(useChatStore.getState().requiresConfirmation).toBe(false);
    expect(useChatStore.getState().confirmationId).toBeNull();
    expect(useChatStore.getState().requiresHighValueConfirmation).toBe(false);

    // Simulate User B logging in
    vi.spyOn(api, "login").mockResolvedValueOnce({
      access_token: "jwt-b",
      token_type: "bearer",
      expires_in: 3600,
      user: { ...MOCK_USER, id: "user-2", email: "bob@example.com", full_name: "Bob" },
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValueOnce({
      ...MOCK_PROFILE,
      id: "prof-2",
      user_id: "user-2",
      diet: "nonveg",
    });

    await useAuthStore.getState().login({ email: "bob@example.com", password: "StrongPassword123!" });
    expect(useAuthStore.getState().user?.email).toBe("bob@example.com");
    expect(useCartStore.getState().cart).toBeNull();
    expect(useChatStore.getState().messages).toEqual([]);
    expect(useChatStore.getState().conversationId).toBeNull();
  });

  it("14. preserves chat transcript and valid pending confirmation when checkout fails", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "createOrderPreview").mockResolvedValueOnce({
      confirmation_id: "conf-fail",
      confirmation_status: "pending",
      expires_at: "2026-12-22T15:00:00Z",
      cart_id: "cart-1",
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      items: [
        {
          dish_id: "D0001",
          dish_name: "Mysore Masala Dosa",
          quantity: 1,
          unit_price: 343,
          line_total: 343,
        },
      ],
      item_count: 1,
      subtotal: 343,
      total_amount: 343,
      delivery_address: "42 MG Road, Bengaluru",
      delivery_lat: 12.9756,
      delivery_lng: 77.6066,
      eta: MOCK_CART.eta,
    });
    vi.spyOn(api, "placeOrder").mockRejectedValueOnce(new Error("Temporary server error."));

    useChatStore.setState({
      conversationId: "conv-fail",
      messages: [
        {
          id: "m-fail",
          role: "assistant",
          content: "Your order preview is ready.",
          toolCalls: [],
          guardrailEvents: [],
          timestamp: "2026-12-22T14:00:00Z",
        },
      ],
      requiresConfirmation: true,
      confirmationId: "conf-fail",
      requiresHighValueConfirmation: false,
    });

    render(
      <MemoryRouter initialEntries={["/checkout"]}>
        <Routes>
          <Route path="/checkout" element={<CheckoutPage />} />
        </Routes>
      </MemoryRouter>
    );

    await user.click(await screen.findByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /place order/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/temporary server error/i);
    expect(useChatStore.getState().messages).toHaveLength(1);
    expect(useChatStore.getState().requiresConfirmation).toBe(true);
    expect(useChatStore.getState().confirmationId).toBe("conf-fail");
  });

  it("15. does not leave user partially authenticated when fetchProfile fails during login or signup", async () => {
    vi.spyOn(api, "login").mockResolvedValueOnce({
      access_token: "jwt-bad-profile",
      token_type: "bearer",
      expires_in: 3600,
      user: MOCK_USER,
    });
    vi.spyOn(api, "fetchProfile").mockRejectedValueOnce(new Error("Profile service unavailable."));

    await expect(
      useAuthStore.getState().login({ email: "priya@example.com", password: "StrongPassword123!" })
    ).rejects.toThrow(/profile service unavailable/i);

    expect(api.getStoredToken()).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().profile).toBeNull();
    expect(useAuthStore.getState().isLoading).toBe(false);
    expect(useAuthStore.getState().error).toMatch(/profile service unavailable/i);

    vi.spyOn(api, "signup").mockResolvedValueOnce({
      access_token: "jwt-bad-signup-profile",
      token_type: "bearer",
      expires_in: 3600,
      user: MOCK_USER,
    });
    vi.spyOn(api, "fetchProfile").mockRejectedValueOnce(new Error("Profile init failed."));

    await expect(
      useAuthStore.getState().signup({
        full_name: "Priya Sharma",
        email: "priya@example.com",
        password: "StrongPassword123!",
      })
    ).rejects.toThrow(/profile init failed/i);

    expect(api.getStoredToken()).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().profile).toBeNull();
  });

  it("16. aborts in-flight chat stream on logout and isolates new session state", async () => {
    let capturedSignal: AbortSignal | undefined;
    const deferred: { resolve: ((value: Response) => void) | null } = { resolve: null };

    vi.spyOn(globalThis, "fetch").mockImplementationOnce((_url, init) => {
      capturedSignal = init?.signal ?? undefined;
      return new Promise<Response>((resolve, reject) => {
        deferred.resolve = resolve;
        capturedSignal?.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });

    useAuthStore.setState({ token: "jwt-a", user: MOCK_USER, profile: MOCK_PROFILE });
    const sendPromise = useChatStore.getState().sendMessage("User A secret query");
    await waitFor(() => expect(capturedSignal).toBeDefined());
    expect(useChatStore.getState().isSending).toBe(true);

    useAuthStore.getState().logout();
    expect(capturedSignal?.aborted).toBe(true);
    await sendPromise;

    // Even if a late response were resolved, User B's state stays empty.
    deferred.resolve?.(
      new Response(
        'event: done\ndata: {"conversation_id":"conv-stale","reply":"Stale User A reply","tool_calls":[],"requires_confirmation":true,"confirmation_id":"conf-stale","requires_high_value_confirmation":true,"guardrail_events":[]}\n\n',
        { status: 200, headers: { "Content-Type": "text/event-stream" } }
      )
    );
    expect(useChatStore.getState().messages).toEqual([]);
    expect(useChatStore.getState().conversationId).toBeNull();
    expect(useChatStore.getState().confirmationId).toBeNull();
    expect(useChatStore.getState().isSending).toBe(false);
    expect(useChatStore.getState().error).toBeNull();
  });

  it("16b. times out a stalled streamAgentChat request cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementationOnce((_url, init) => {
      const sig = init?.signal;
      return new Promise<Response>((_resolve, reject) => {
        sig?.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });

    await expect(
      api.streamAgentChat("Hello", null, {}, { timeoutMs: 25 })
    ).rejects.toThrow(/timed out/i);
  });

  it("17. stops Thinking state safely when SSE closes without done or error event", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ token: "jwt", user: MOCK_USER, profile: MOCK_PROFILE });

    const emptyStream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(emptyStream, { status: 200, headers: { "Content-Type": "text/event-stream" } })
    );

    render(
      <MemoryRouter>
        <ChatPage />
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText(/message twiggy genie/i), "Hi Genie");
    await user.click(screen.getByRole("button", { name: /send message/i }));

    expect(
      (await screen.findAllByText(/response ended before completion/i)).length
    ).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("Thinking...")).not.toBeInTheDocument();
    expect(useChatStore.getState().isSending).toBe(false);
  });

  it("18. clears stale auth error when navigating between login and signup", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "login").mockRejectedValueOnce(new Error("Invalid credentials."));

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
        </Routes>
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText(/email address/i), "priya@example.com");
    await user.type(screen.getByLabelText(/password/i), "wrongpass");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid credentials/i);

    await user.click(screen.getByRole("link", { name: /create one/i }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(useAuthStore.getState().error).toBeNull();
  });

  it("19. CheckoutPage trusts backend requires_high_value_confirmation over hardcoded total", async () => {
    const basePreview: OrderPreviewResponse = {
      confirmation_id: "conf-flag",
      confirmation_status: "pending",
      expires_at: "2026-12-22T15:00:00Z",
      cart_id: "cart-1",
      restaurant_id: "R001",
      restaurant_name: "Chaat Hub 1",
      items: [
        {
          dish_id: "D0001",
          dish_name: "Mysore Masala Dosa",
          quantity: 1,
          unit_price: 500,
          line_total: 500,
        },
      ],
      item_count: 1,
      subtotal: 500,
      total_amount: 500,
      delivery_address: "42 MG Road, Bengaluru",
      delivery_lat: 12.9756,
      delivery_lng: 77.6066,
      eta: MOCK_CART.eta,
      requires_high_value_confirmation: true,
      high_value_threshold: 400,
    };

    // Case A: backend says true even though total_amount (500) <= 2000 -> MUST show 2nd checkbox.
    vi.spyOn(api, "createOrderPreview").mockResolvedValueOnce(basePreview);
    const { unmount } = render(
      <MemoryRouter initialEntries={["/checkout"]}>
        <Routes>
          <Route path="/checkout" element={<CheckoutPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByText(/exceeds ₹400/i)).toBeInTheDocument();
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    unmount();

    // Case B: backend says false even though total_amount (2500) > 2000 -> only 1 checkbox.
    vi.spyOn(api, "createOrderPreview").mockResolvedValueOnce({
      ...basePreview,
      subtotal: 2500,
      total_amount: 2500,
      requires_high_value_confirmation: false,
      high_value_threshold: 3000,
    });
    render(
      <MemoryRouter initialEntries={["/checkout"]}>
        <Routes>
          <Route path="/checkout" element={<CheckoutPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(await screen.findByRole("button", { name: /place order/i })).toBeInTheDocument();
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect(screen.queryByText(/high-value order protection/i)).not.toBeInTheDocument();
  });
});
