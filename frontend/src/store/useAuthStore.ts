import { create } from "zustand";
import {
  extractApiErrorMessage,
  fetchMe,
  fetchProfile,
  getStoredToken,
  login as apiLogin,
  setStoredToken,
  setUnauthorizedHandler,
  signup as apiSignup,
} from "../services/api";
import type { LoginRequest, ProfileResponse, SignupRequest, UserResponse } from "../types/api";
import { runSessionResets } from "./sessionReset";

interface AuthState {
  token: string | null;
  user: UserResponse | null;
  profile: ProfileResponse | null;
  isInitialized: boolean;
  isLoading: boolean;
  error: string | null;
  initialize: () => Promise<void>;
  login: (payload: LoginRequest) => Promise<void>;
  signup: (payload: SignupRequest) => Promise<void>;
  logout: () => void;
  setProfile: (profile: ProfileResponse) => void;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  token: getStoredToken(),
  user: null,
  profile: null,
  isInitialized: false,
  isLoading: false,
  error: null,

  initialize: async () => {
    setUnauthorizedHandler(() => {
      runSessionResets();
      set({ token: null, user: null, profile: null, error: "Session expired. Please sign in again." });
    });
    const token = getStoredToken();
    if (!token) {
      set({ token: null, user: null, profile: null, isInitialized: true });
      return;
    }
    set({ isLoading: true });
    try {
      const [user, profile] = await Promise.all([fetchMe(), fetchProfile()]);
      set({ token, user, profile, isInitialized: true, isLoading: false, error: null });
    } catch {
      setStoredToken(null);
      set({ token: null, user: null, profile: null, isInitialized: true, isLoading: false });
    }
  },

  login: async (payload) => {
    set({ isLoading: true, error: null });
    try {
      const auth = await apiLogin(payload);
      setStoredToken(auth.access_token);
      let profile: ProfileResponse;
      try {
        profile = await fetchProfile();
      } catch (profileErr) {
        setStoredToken(null);
        throw profileErr;
      }
      runSessionResets();
      set({ token: auth.access_token, user: auth.user, profile, isLoading: false, error: null });
    } catch (err) {
      setStoredToken(null);
      const message = extractApiErrorMessage(err, "Invalid email or password.");
      set({ token: null, user: null, profile: null, isLoading: false, error: message });
      throw new Error(message);
    }
  },

  signup: async (payload) => {
    set({ isLoading: true, error: null });
    try {
      const auth = await apiSignup(payload);
      setStoredToken(auth.access_token);
      let profile: ProfileResponse;
      try {
        profile = await fetchProfile();
      } catch (profileErr) {
        setStoredToken(null);
        throw profileErr;
      }
      runSessionResets();
      set({ token: auth.access_token, user: auth.user, profile, isLoading: false, error: null });
    } catch (err) {
      setStoredToken(null);
      const message = extractApiErrorMessage(err, "Unable to create account.");
      set({ token: null, user: null, profile: null, isLoading: false, error: message });
      throw new Error(message);
    }
  },

  logout: () => {
    setStoredToken(null);
    runSessionResets();
    set({ token: null, user: null, profile: null, error: null });
  },

  setProfile: (profile) => set({ profile }),
  clearError: () => set({ error: null }),
}));
