import {
  MutationCache,
  QueryCache,
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  type OrderSummary,
  type ProfilePatchRequest,
  StatusChangedEventSchema,
} from "@twiggy/schemas";
import { useCallback, useEffect } from "react";
import { api } from "@/lib/api-client/client";
import { ApiError } from "@/lib/api-client/errors";

const ME = ["me"];
const CART = ["cart"];
const TOKENS = ["tokens"];
const ACTIVE_ORDER = ["orders", "active"];

const isUnreachable = (error: unknown) => error instanceof ApiError && error.unreachable;
export const isSignedOut = (error: unknown) => error instanceof ApiError && error.signedOut;

/** Asking who is signed in fails too then, and that makes the app shell say the session ended. */
export function useRecheckSession() {
  const client = useQueryClient();
  return useCallback(
    (error: unknown) => {
      if (isSignedOut(error)) void client.invalidateQueries({ queryKey: ME });
    },
    [client],
  );
}

export function createQueryClient(): QueryClient {
  // Asking who is signed in fails too, and that makes the app shell say the session ended.
  const recheck = (error: unknown) => {
    if (isSignedOut(error)) void client.invalidateQueries({ queryKey: ME });
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (query.queryKey[0] !== ME[0]) recheck(error);
      },
    }),
    mutationCache: new MutationCache({ onError: recheck }),
    defaultOptions: {
      queries: {
        staleTime: 10_000,
        retry: (failures, error) => failures < 3 && isUnreachable(error),
      },
    },
  });
  return client;
}

export const useMe = () => useQuery({ queryKey: ME, queryFn: api.me });
export const useCart = () => useQuery({ queryKey: CART, queryFn: api.cart });
export const useTokens = () => useQuery({ queryKey: TOKENS, queryFn: api.tokens });

export function useSignIn(kind: "signup" | "login") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api[kind],
    // Whoever used this browser before may have left their cart in memory.
    onSuccess: () => client.clear(),
  });
}

/** What orders when it is said alone in voice mode. */
export const useVoicePhrases = () =>
  useQuery({ queryKey: ["voice-phrases"], queryFn: api.voicePhrases });

/** Makes Genie forget all past orders. */
export const useForget = () => useMutation({ mutationFn: api.forget });

export const useSignOut = () => useMutation({ mutationFn: api.logout });

export function useUpdateProfile() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (changes: ProfilePatchRequest) => api.updateProfile(changes),
    onSuccess: () => client.invalidateQueries({ queryKey: ME }),
  });
}

export function useCartChanges() {
  const client = useQueryClient();
  const reload = () => client.invalidateQueries({ queryKey: CART });
  // Also after a failure: an assistant may have changed the cart in the meantime.
  const options = { scope: { id: "cart" }, onSettled: reload };
  return {
    change: useMutation({
      ...options,
      mutationFn: ({ id, quantity }: { id: string; quantity: number }) =>
        api.changeCartItem(id, { quantity }),
    }),
    remove: useMutation({ ...options, mutationFn: api.removeCartItem }),
    clear: useMutation({ ...options, mutationFn: api.clearCart }),
  };
}

/** For when something else changed the cart or placed an order, such as Genie. */
export function useReloadCartAndOrder() {
  const client = useQueryClient();
  return useCallback(() => {
    void client.invalidateQueries({ queryKey: CART });
    void client.invalidateQueries({ queryKey: ACTIVE_ORDER });
  }, [client]);
}

export const usePlaceOrder = () =>
  useMutation({ mutationFn: api.placeOrder, onSettled: useReloadCartAndOrder() });

const RECONNECT_MS = 3_000;

/** The order that is on its way, with its status as it changes. */
export function useActiveOrder() {
  const client = useQueryClient();
  const order = useQuery({
    queryKey: ACTIVE_ORDER,
    queryFn: api.activeOrder,
    // Catches what the live updates missed, and takes a finished order away after a while.
    refetchInterval: ({ state }) => (state.data ? 30_000 : false),
  });
  const id = order.data?.id;
  useEffect(() => {
    if (!id) return;
    let events: EventSource;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // A new connection tells everything from the start, and the status must not jump back.
    let latest = "";
    const show = (status: OrderSummary["status"]) =>
      client.setQueryData<OrderSummary | null>(
        ACTIVE_ORDER,
        (now) => now && (now.id === id ? { ...now, status } : now),
      );
    const connect = () => {
      events = new EventSource(`/events/orders/${id}`);
      events.addEventListener("status_changed", ({ data }) => {
        const event = StatusChangedEventSchema.safeParse(JSON.parse(data));
        if (!event.success || event.data.at <= latest) return;
        latest = event.data.at;
        show(event.data.status);
      });
      // The server has nothing more to say after these two.
      for (const [name, status] of [
        ["delivered", "DELIVERED"],
        ["cancelled", "CANCELLED"],
      ] as const) {
        events.addEventListener(name, () => {
          show(status);
          events.close();
        });
      }
      // Browsers come back by themselves after a lost connection, but give up after an error page.
      events.addEventListener("error", () => {
        if (events.readyState === EventSource.CLOSED) timer = setTimeout(connect, RECONNECT_MS);
      });
    };
    connect();
    return () => {
      clearTimeout(timer);
      events.close();
    };
  }, [client, id]);
  return order;
}

export function useCreateToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (label: string) => api.createToken({ label }),
    // The answer holds the raw token, so it is dropped as soon as nothing shows it.
    gcTime: 0,
    onSuccess: () => client.invalidateQueries({ queryKey: TOKENS }),
  });
}

export function useRevokeToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.revokeToken,
    onSettled: () => client.invalidateQueries({ queryKey: TOKENS }),
  });
}
