import {
  MutationCache,
  QueryCache,
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { ProfilePatchRequest } from "@twiggy/schemas";
import { api } from "@/lib/api-client/client";
import { ApiError } from "@/lib/api-client/errors";

const ME = ["me"];
const CART = ["cart"];
const TOKENS = ["tokens"];

const isUnreachable = (error: unknown) => error instanceof ApiError && error.unreachable;
export const isSignedOut = (error: unknown) => error instanceof ApiError && error.signedOut;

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
