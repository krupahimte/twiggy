"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type GroupResponse,
  ItemAddedEventSchema,
  type OrderPlaceRequest,
  ParticipantJoinedEventSchema,
} from "@twiggy/schemas";
import { useEffect, useState } from "react";
import { api } from "@/lib/api-client/client";
import { useReloadCartAndOrder } from "@/lib/queries";
import { t } from "@/lib/strings";

const RECONNECT_MS = 3_000;
// Catches what the live updates missed, and a group whose time is up.
const POLL_MS = 30_000;
const EVENTS = [
  "participant_joined",
  "participant_left",
  "item_added",
  "item_updated",
  "item_removed",
  "cart_closed",
  "order_placed",
];

const keyOf = (id: string) => ["group", id];
export const isRunning = (group?: GroupResponse) =>
  group?.status === "open" || group?.status === "closed";

/** What just happened, for those who cannot see it. Null for what is not worth a sentence. */
function newsOf(name: string, data: string, group?: GroupResponse): string | null {
  const raw: unknown = JSON.parse(data);
  if (name === "participant_joined") {
    const event = ParticipantJoinedEventSchema.safeParse(raw);
    return event.success ? t.group.joined(event.data.participant.name) : null;
  }
  if (name === "item_added") {
    const event = ItemAddedEventSchema.safeParse(raw);
    if (!event.success) return null;
    const { participant_id: id, dish_name: dish } = event.data.item;
    const who = group?.participants.find((one) => one.id === id);
    return who && id !== group?.my_participant_id ? t.group.added(who.name, dish) : null;
  }
  return null;
}

/** A group as everyone in it sees it, live. */
export function useGroupRoom(id: string) {
  const client = useQueryClient();
  const [news, setNews] = useState("");
  const group = useQuery({
    queryKey: keyOf(id),
    queryFn: () => api.group(id),
    refetchInterval: ({ state }) => (isRunning(state.data) ? POLL_MS : false),
  });
  const running = isRunning(group.data);
  useEffect(() => {
    if (!running) return;
    let events: EventSource;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // An event only says that something changed. The group itself always comes from one place, so
    // events that arrive twice, late or in the wrong order do no harm.
    const reload = () => void client.invalidateQueries({ queryKey: keyOf(id) });
    const connect = () => {
      events = new EventSource(`/events/groups/${id}`);
      // From here on nothing is missed, but something may have happened before.
      events.addEventListener("open", reload);
      for (const name of EVENTS) {
        events.addEventListener(name, ({ data }) => {
          const said = newsOf(name, data, client.getQueryData(keyOf(id)));
          if (said) setNews(said);
          reload();
        });
      }
      // Browsers come back by themselves after a lost connection, but give up after an error page.
      events.addEventListener("error", () => {
        if (events.readyState !== EventSource.CLOSED) return;
        reload();
        timer = setTimeout(connect, RECONNECT_MS);
      });
    };
    connect();
    return () => {
      clearTimeout(timer);
      events.close();
    };
  }, [client, id, running]);
  return { group, news };
}

export const useGroupMenu = (id: string) =>
  useQuery({ queryKey: ["group-menu", id], queryFn: () => api.groupMenu(id), staleTime: 60_000 });

export function useGroupChanges(id: string) {
  const client = useQueryClient();
  const options = {
    scope: { id: `group-${id}` },
    onSettled: () => client.invalidateQueries({ queryKey: keyOf(id) }),
  };
  return {
    add: useMutation({
      ...options,
      mutationFn: ({ dish, shared }: { dish: string; shared: boolean }) =>
        api.addGroupItem(id, { dish_id: dish, quantity: 1, is_shared: shared }),
    }),
    change: useMutation({
      ...options,
      mutationFn: ({ item, quantity }: { item: string; quantity: number }) =>
        api.changeGroupItem(id, item, { quantity }),
    }),
    remove: useMutation({
      ...options,
      mutationFn: (item: string) => api.removeGroupItem(id, item),
    }),
    review: useMutation({
      ...options,
      mutationFn: async (status: GroupResponse["status"]) => {
        if (status === "open") {
          // If something is wrong, everyone can still fix it. There is no way to open it again.
          await api.previewGroup(id);
          await api.closeGroup(id);
        }
        return api.previewGroup(id);
      },
    }),
  };
}

export function usePlaceGroup(id: string) {
  const client = useQueryClient();
  const reload = useReloadCartAndOrder();
  return useMutation({
    mutationFn: (body: OrderPlaceRequest) => api.placeGroup(id, body),
    onSettled: () => {
      reload();
      return client.invalidateQueries({ queryKey: keyOf(id) });
    },
  });
}

export const useRevokeLink = (id: string) =>
  useMutation({ mutationFn: () => api.revokeGroupLink(id) });
