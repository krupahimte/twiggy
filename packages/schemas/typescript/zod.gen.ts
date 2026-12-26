// Do not edit. Change the Python models, then run: pnpm schemas:generate

import * as z from "zod";

/**
 * AgentMemoriesRequest
 *
 * The first message of a chat, to find past orders that fit it.
 */
export const AgentMemoriesRequestSchema = z.strictObject({
  text: z.string().min(1).max(4000),
});

export type AgentMemoriesRequest = z.infer<typeof AgentMemoriesRequestSchema>;

/**
 * AgentMemoriesResponse
 */
export const AgentMemoriesResponseSchema = z.object({
  memories: z.array(z.string()),
});

export type AgentMemoriesResponse = z.infer<typeof AgentMemoriesResponseSchema>;

/**
 * AgentToolMessage
 */
export const AgentToolMessageSchema = z.strictObject({
  role: z.literal("tool"),
  call_id: z.string().min(1).max(256),
  name: z.string().regex(/^[a-zA-Z0-9_-]{1,64}$/),
  content: z.string().max(200000),
});

export type AgentToolMessage = z.infer<typeof AgentToolMessageSchema>;

/**
 * AgentUserMessage
 */
export const AgentUserMessageSchema = z.strictObject({
  role: z.literal("user"),
  text: z.string().min(1).max(4000),
});

export type AgentUserMessage = z.infer<typeof AgentUserMessageSchema>;

/**
 * Allergen
 *
 * The 14 allergens that EU law requires food businesses to declare.
 */
export const AllergenSchema = z.enum([
  "celery",
  "crustaceans",
  "dairy",
  "egg",
  "fish",
  "gluten",
  "lupin",
  "molluscs",
  "mustard",
  "peanut",
  "sesame",
  "soy",
  "sulphites",
  "tree_nut",
]);

export type Allergen = z.infer<typeof AllergenSchema>;

/**
 * CartClosedEvent
 *
 * Inferred: every field.
 */
export const CartClosedEventSchema = z.object({
  at: z.iso.datetime(),
});

export type CartClosedEvent = z.infer<typeof CartClosedEventSchema>;

/**
 * CartItemAddRequest
 */
export const CartItemAddRequestSchema = z.strictObject({
  dish_id: z.uuid(),
  quantity: z.int().gte(1).lte(50),
});

export type CartItemAddRequest = z.infer<typeof CartItemAddRequestSchema>;

/**
 * CartItemResponse
 *
 * `price_paise` is the price of one.
 */
export const CartItemResponseSchema = z.object({
  id: z.uuid(),
  dish_id: z.uuid(),
  dish_name: z.string(),
  quantity: z.int().gte(1).lte(50),
  price_paise: z.int().gte(0).lte(2147483647),
});

export type CartItemResponse = z.infer<typeof CartItemResponseSchema>;

/**
 * CartItemUpdateRequest
 */
export const CartItemUpdateRequestSchema = z.strictObject({
  quantity: z.int().gte(1).lte(50),
});

export type CartItemUpdateRequest = z.infer<typeof CartItemUpdateRequestSchema>;

/**
 * CartResponse
 *
 * The active cart.
 *
 * Inferred: `restaurant_id` can be null, because an empty cart has no restaurant.
 */
export const CartResponseSchema = z.object({
  id: z.uuid(),
  restaurant_id: z.uuid().nullable(),
  items: z.array(CartItemResponseSchema),
  subtotal_paise: z.int().gte(0).lte(2147483647),
  updated_at: z.iso.datetime(),
});

export type CartResponse = z.infer<typeof CartResponseSchema>;

export const ComponentStateSchema = z.enum(["ok", "down"]);

export type ComponentState = z.infer<typeof ComponentStateSchema>;

/**
 * Diet
 */
export const DietSchema = z.enum(["veg", "nonveg", "jain", "eggetarian"]);

export type Diet = z.infer<typeof DietSchema>;

/**
 * DishResponse
 *
 * One dish, in a menu or on its own.
 *
 * Inferred: every field.
 */
export const DishResponseSchema = z.object({
  id: z.uuid(),
  restaurant_id: z.uuid(),
  name: z.string(),
  description: z.string().nullable(),
  cuisine: z.string(),
  is_veg: z.boolean(),
  is_jain: z.boolean(),
  is_eggetarian: z.boolean(),
  spice_level: z.int().gte(0).lte(5),
  allergens: z.array(AllergenSchema),
  price_paise: z.int().gte(0).lte(2147483647),
  prep_time_min: z.int(),
  rating: z.number().gte(0).lte(5),
  is_available: z.boolean(),
});

export type DishResponse = z.infer<typeof DishResponseSchema>;

/**
 * DishPage
 */
export const DishPageSchema = z.object({
  items: z.array(DishResponseSchema),
  next_cursor: z.string().nullable(),
  page_size: z.int(),
});

export type DishPage = z.infer<typeof DishPageSchema>;

/**
 * ErrorCode
 */
export const ErrorCodeSchema = z.enum([
  "AUTH_INVALID_CREDENTIALS",
  "AUTH_EMAIL_TAKEN",
  "AUTH_WEAK_PASSWORD",
  "AUTH_TOKEN_MISSING",
  "AUTH_TOKEN_INVALID",
  "AUTH_TOKEN_REVOKED",
  "AUTH_SESSION_EXPIRED",
  "AUTH_CSRF_MISMATCH",
  "AUTH_NOT_PERMITTED",
  "AUTH_PROFILE_REQUIRED",
  "VALIDATION_EMAIL_INVALID",
  "VALIDATION_FIELD_REQUIRED",
  "VALIDATION_FIELD_UNKNOWN",
  "VALIDATION_OUT_OF_RANGE",
  "VALIDATION_ENUM_INVALID",
  "VALIDATION_MALFORMED_JSON",
  "GUARDRAIL_ALLERGEN",
  "GUARDRAIL_DIET",
  "GUARDRAIL_INJECTION_DETECTED",
  "GUARDRAIL_BUDGET_EXCEEDED",
  "CART_EMPTY",
  "CART_RESTAURANT_MISMATCH",
  "CART_RESTAURANT_CLOSED",
  "CART_ITEM_NOT_FOUND",
  "ORDER_BUDGET_NOT_CONFIRMED",
  "ORDER_NOT_CANCELLABLE",
  "ORDER_NOT_FOUND",
  "ORDER_RESTAURANT_CLOSED",
  "CONFIRMATION_EXPIRED",
  "CONFIRMATION_INVALID",
  "CONFIRMATION_FOREIGN",
  "CONFIRMATION_CONSUMED",
  "CONFIRMATION_SCOPE_MISMATCH",
  "GROUP_EXPIRED",
  "GROUP_CLOSED",
  "GROUP_FULL",
  "GROUP_NOT_HOST",
  "GROUP_PARTICIPANT_NOT_FOUND",
  "GROUP_SHARE_TOKEN_INVALID",
  "VOICE_PHRASE_NOT_MATCHED",
  "VOICE_SESSION_EXPIRED",
  "VOICE_FALLBACK_UNAVAILABLE",
  "RATE_LIMIT",
  "UPSTREAM_LLM_EXHAUSTED",
  "UPSTREAM_LLM_UNAVAILABLE",
  "UPSTREAM_DB_UNAVAILABLE",
  "UPSTREAM_REDIS_UNAVAILABLE",
  "TOKEN_LABEL_TAKEN",
  "NOT_FOUND",
  "METHOD_NOT_ALLOWED",
  "INTERNAL",
]);

export type ErrorCode = z.infer<typeof ErrorCodeSchema>;

/**
 * EtaUpdatedEvent
 *
 * Inferred: every field.
 */
export const EtaUpdatedEventSchema = z.object({
  eta_minutes: z.int(),
  at: z.iso.datetime(),
});

export type EtaUpdatedEvent = z.infer<typeof EtaUpdatedEventSchema>;

/**
 * EvalTokenRequest
 */
export const EvalTokenRequestSchema = z.strictObject({
  diet: DietSchema,
  allergens: z.array(AllergenSchema),
  city: z.string().min(1).max(120),
  budget_paise: z.int().gte(0).lte(2147483647),
});

export type EvalTokenRequest = z.infer<typeof EvalTokenRequestSchema>;

/**
 * EvalTokenResponse
 */
export const EvalTokenResponseSchema = z.object({
  token: z.string(),
  user_id: z.uuid(),
});

export type EvalTokenResponse = z.infer<typeof EvalTokenResponseSchema>;

/**
 * GroupCreateRequest
 */
export const GroupCreateRequestSchema = z.strictObject({
  restaurant_id: z.uuid(),
  max_participants: z.int().gte(2).lte(10).optional().default(10),
});

export type GroupCreateRequest = z.infer<typeof GroupCreateRequestSchema>;

/**
 * GroupCreatedResponse
 *
 * The share token appears only inside `share_url`.
 */
export const GroupCreatedResponseSchema = z.object({
  id: z.uuid(),
  share_url: z.string(),
  expires_at: z.iso.datetime(),
  max_participants: z.int(),
  host_participant_id: z.uuid(),
});

export type GroupCreatedResponse = z.infer<typeof GroupCreatedResponseSchema>;

/**
 * GroupItemAddRequest
 */
export const GroupItemAddRequestSchema = z.strictObject({
  dish_id: z.uuid(),
  quantity: z.int().gte(1).lte(50),
  is_shared: z.boolean().optional().default(false),
});

export type GroupItemAddRequest = z.infer<typeof GroupItemAddRequestSchema>;

/**
 * GroupItemPatchRequest
 */
export const GroupItemPatchRequestSchema = z.strictObject({
  quantity: z.int().gte(1).lte(50).optional(),
  is_shared: z.boolean().optional(),
});

export type GroupItemPatchRequest = z.infer<typeof GroupItemPatchRequestSchema>;

/**
 * GroupItemResponse
 *
 * `price_paise` is the price of one.
 *
 * Inferred: every field except is_shared.
 */
export const GroupItemResponseSchema = z.object({
  id: z.uuid(),
  participant_id: z.uuid(),
  dish_id: z.uuid(),
  dish_name: z.string(),
  quantity: z.int().gte(1).lte(50),
  price_paise: z.int().gte(0).lte(2147483647),
  is_shared: z.boolean(),
});

export type GroupItemResponse = z.infer<typeof GroupItemResponseSchema>;

/**
 * GroupJoinRequest
 *
 * `name` may be left out only by a signed-in user, which the service checks.
 *
 * `allergens` is required, so leaving it out cannot pass for "no allergies".
 */
export const GroupJoinRequestSchema = z.strictObject({
  share_token: z.string().min(1).max(128),
  name: z.string().min(1).max(120).nullish().default(null),
  diet: DietSchema,
  allergens: z.array(AllergenSchema),
  share_allergens_with_host: z.boolean().optional().default(true),
});

export type GroupJoinRequest = z.infer<typeof GroupJoinRequestSchema>;

/**
 * GroupJoinResponse
 */
export const GroupJoinResponseSchema = z.object({
  participant_id: z.uuid(),
  is_guest: z.boolean(),
});

export type GroupJoinResponse = z.infer<typeof GroupJoinResponseSchema>;

/**
 * GroupParticipantResponse
 *
 * `allergens` is null when the participant chose not to share them. It is never emptied
 * instead, because an empty list means "no allergies".
 *
 * Inferred: null for `allergens`, and `left_at`.
 */
export const GroupParticipantResponseSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  is_host: z.boolean(),
  diet: DietSchema,
  allergens: z.array(AllergenSchema).nullable(),
  left_at: z.iso.datetime().nullable(),
});

export type GroupParticipantResponse = z.infer<typeof GroupParticipantResponseSchema>;

/**
 * GroupStatus
 */
export const GroupStatusSchema = z.enum(["open", "closed", "expired", "ordered"]);

export type GroupStatus = z.infer<typeof GroupStatusSchema>;

/**
 * GroupTotals
 *
 * Inferred: grouping the three totals under one name for item changes.
 */
export const GroupTotalsSchema = z.object({
  totals_by_participant_paise: z.record(z.string(), z.int().gte(0).lte(2147483647)),
  shared_total_paise: z.int().gte(0).lte(2147483647),
  grand_total_paise: z.int().gte(0).lte(2147483647),
});

export type GroupTotals = z.infer<typeof GroupTotalsSchema>;

/**
 * GroupItemChangeResponse
 *
 * Returned after adding or changing an item.
 *
 * Inferred: the names `item` and `totals`, and using the same shape for changes.
 */
export const GroupItemChangeResponseSchema = z.object({
  item: GroupItemResponseSchema,
  totals: GroupTotalsSchema,
});

export type GroupItemChangeResponse = z.infer<typeof GroupItemChangeResponseSchema>;

/**
 * ItemAddedEvent
 *
 * Inferred: every field.
 */
export const ItemAddedEventSchema = z.object({
  item: GroupItemResponseSchema,
  totals: GroupTotalsSchema,
});

export type ItemAddedEvent = z.infer<typeof ItemAddedEventSchema>;

/**
 * ItemRemovedEvent
 *
 * Inferred: every field.
 */
export const ItemRemovedEventSchema = z.object({
  item_id: z.uuid(),
  totals: GroupTotalsSchema,
});

export type ItemRemovedEvent = z.infer<typeof ItemRemovedEventSchema>;

/**
 * ItemUpdatedEvent
 *
 * Inferred: every field.
 */
export const ItemUpdatedEventSchema = z.object({
  item: GroupItemResponseSchema,
  totals: GroupTotalsSchema,
});

export type ItemUpdatedEvent = z.infer<typeof ItemUpdatedEventSchema>;

export const JsonValueSchema = z.unknown();

export type JsonValue = z.infer<typeof JsonValueSchema>;

/**
 * AgentTool
 */
export const AgentToolSchema = z.strictObject({
  name: z.string().regex(/^[a-zA-Z0-9_-]{1,64}$/),
  description: z.string().max(4000),
  parameters: z.record(z.string(), JsonValueSchema),
});

export type AgentTool = z.infer<typeof AgentToolSchema>;

/**
 * AgentToolCall
 */
export const AgentToolCallSchema = z.strictObject({
  id: z.string().min(1).max(256),
  name: z.string().regex(/^[a-zA-Z0-9_-]{1,64}$/),
  arguments: z.record(z.string(), JsonValueSchema),
  signature: z.string().nullable(),
});

export type AgentToolCall = z.infer<typeof AgentToolCallSchema>;

/**
 * AgentAssistantMessage
 */
export const AgentAssistantMessageSchema = z.strictObject({
  role: z.literal("assistant"),
  text: z.string().max(20000),
  tool_calls: z.array(AgentToolCallSchema).max(32),
});

export type AgentAssistantMessage = z.infer<typeof AgentAssistantMessageSchema>;

/**
 * AgentCompletionRequest
 */
export const AgentCompletionRequestSchema = z.strictObject({
  system: z.string().min(1).max(20000),
  messages: z
    .array(z.union([AgentUserMessageSchema, AgentAssistantMessageSchema, AgentToolMessageSchema]))
    .min(1)
    .max(400),
  tools: z.array(AgentToolSchema).max(32),
  temperature: z.number().gte(0).lte(2).nullish().default(null),
  seed: z.int().nullish().default(null),
  max_tokens: z.int().gte(1).lte(8192).nullish().default(null),
});

export type AgentCompletionRequest = z.infer<typeof AgentCompletionRequestSchema>;

/**
 * AgentCompletionResponse
 */
export const AgentCompletionResponseSchema = z.object({
  provider: z.string(),
  model: z.string(),
  text: z.string(),
  tool_calls: z.array(AgentToolCallSchema),
  cut_off: z.boolean(),
  input_tokens: z.int(),
  output_tokens: z.int(),
});

export type AgentCompletionResponse = z.infer<typeof AgentCompletionResponseSchema>;

/**
 * AgentTurnCall
 *
 * One tool call as it really ran, with the answer that the model saw.
 */
export const AgentTurnCallSchema = z.strictObject({
  name: z.string().regex(/^[a-zA-Z0-9_-]{1,64}$/),
  arguments: JsonValueSchema,
  result: JsonValueSchema,
  ms: z.int().gte(0),
});

export type AgentTurnCall = z.infer<typeof AgentTurnCallSchema>;

/**
 * AgentTurnLogRequest
 *
 * A finished turn that began with speech, with all that is needed to play it again.
 */
export const AgentTurnLogRequestSchema = z.strictObject({
  session_id: z.uuid(),
  turn_index: z.int().gte(0).lte(32767),
  voice_session_id: z.uuid(),
  user_message: z.string().min(1).max(4000),
  system_prompt: z.string().min(1).max(20000),
  tool_definitions: z.array(AgentToolSchema).max(32),
  llm_model: z.string().min(1).max(120),
  llm_provider: z.string().min(1).max(120),
  llm_params: z.record(z.string(), JsonValueSchema),
  tool_calls: z.array(AgentTurnCallSchema).max(256),
  final_output: z.string().max(40000),
  latency_ms: z.int().gte(0),
});

export type AgentTurnLogRequest = z.infer<typeof AgentTurnLogRequestSchema>;

/**
 * ErrorBody
 */
export const ErrorBodySchema = z.object({
  code: ErrorCodeSchema,
  message: z.string(),
  details: z.record(z.string(), JsonValueSchema),
  request_id: z.string(),
});

export type ErrorBody = z.infer<typeof ErrorBodySchema>;

/**
 * ErrorResponse
 *
 * The REST error envelope.
 */
export const ErrorResponseSchema = z.object({
  error: ErrorBodySchema,
});

export type ErrorResponse = z.infer<typeof ErrorResponseSchema>;

/**
 * LlmHealth
 */
export const LlmHealthSchema = z.object({
  primary: ComponentStateSchema,
  fallback: ComponentStateSchema,
});

export type LlmHealth = z.infer<typeof LlmHealthSchema>;

/**
 * HealthResponse
 *
 * Inferred: the values other than "ok", and nesting the two language model states.
 */
export const HealthResponseSchema = z.object({
  status: z.enum(["ok", "degraded"]),
  version: z.string(),
  db: ComponentStateSchema,
  redis: ComponentStateSchema,
  llm: LlmHealthSchema.nullish().default(null),
});

export type HealthResponse = z.infer<typeof HealthResponseSchema>;

/**
 * LoginRequest
 *
 * Skips the strength rules, so a weak guess fails like any other wrong password.
 */
export const LoginRequestSchema = z.strictObject({
  email: z.email().max(320),
  password: z.string().min(1).max(128),
});

export type LoginRequest = z.infer<typeof LoginRequestSchema>;

/**
 * MemoriesPurgedResponse
 *
 * How many past orders the assistant has just forgotten.
 */
export const MemoriesPurgedResponseSchema = z.object({
  forgotten: z.int(),
});

export type MemoriesPurgedResponse = z.infer<typeof MemoriesPurgedResponseSchema>;

/**
 * OpenHours
 *
 * Local time. A close earlier than the open means it closes after midnight.
 */
export const OpenHoursSchema = z.object({
  open: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/),
  close: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/),
});

export type OpenHours = z.infer<typeof OpenHoursSchema>;

/**
 * OrderCancelRequest
 */
export const OrderCancelRequestSchema = z.strictObject({
  reason: z.string().max(200).nullish().default(null),
});

export type OrderCancelRequest = z.infer<typeof OrderCancelRequestSchema>;

/**
 * OrderCancelledEvent
 *
 * Inferred: every field.
 */
export const OrderCancelledEventSchema = z.object({
  reason: z.string().nullable(),
  at: z.iso.datetime(),
});

export type OrderCancelledEvent = z.infer<typeof OrderCancelledEventSchema>;

/**
 * OrderDeliveredEvent
 *
 * Inferred: every field.
 */
export const OrderDeliveredEventSchema = z.object({
  at: z.iso.datetime(),
});

export type OrderDeliveredEvent = z.infer<typeof OrderDeliveredEventSchema>;

/**
 * OrderItemResponse
 *
 * A line as it was when the order was placed.
 *
 * Inferred: every field.
 */
export const OrderItemResponseSchema = z.object({
  id: z.uuid(),
  dish_id: z.uuid(),
  dish_name: z.string(),
  quantity: z.int().gte(1).lte(50),
  price_paise_at_order: z.int().gte(0).lte(2147483647),
});

export type OrderItemResponse = z.infer<typeof OrderItemResponseSchema>;

/**
 * OrderPlaceRequest
 */
export const OrderPlaceRequestSchema = z.strictObject({
  confirmation_id: z.uuid(),
  budget_confirmed: z.boolean().optional().default(false),
});

export type OrderPlaceRequest = z.infer<typeof OrderPlaceRequestSchema>;

/**
 * OrderPlacedEvent
 *
 * Inferred: every field.
 */
export const OrderPlacedEventSchema = z.object({
  order_id: z.uuid(),
  at: z.iso.datetime(),
});

export type OrderPlacedEvent = z.infer<typeof OrderPlacedEventSchema>;

/**
 * OrderPreviewRequest
 *
 * Without a `cart_id`, the active cart is used.
 */
export const OrderPreviewRequestSchema = z.strictObject({
  cart_id: z.uuid().nullish().default(null),
});

export type OrderPreviewRequest = z.infer<typeof OrderPreviewRequestSchema>;

/**
 * OrderSource
 */
export const OrderSourceSchema = z.enum(["solo", "group", "voice", "voice_group"]);

export type OrderSource = z.infer<typeof OrderSourceSchema>;

/**
 * OrderStatus
 */
export const OrderStatusSchema = z.enum([
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
  "CANCELLED",
]);

export type OrderStatus = z.infer<typeof OrderStatusSchema>;

/**
 * OrderEventResponse
 *
 * One step in the timeline.
 *
 * Inferred: `note`.
 */
export const OrderEventResponseSchema = z.object({
  status: OrderStatusSchema,
  at: z.iso.datetime(),
  note: z.string().nullable(),
});

export type OrderEventResponse = z.infer<typeof OrderEventResponseSchema>;

/**
 * ParticipantJoinedEvent
 *
 * Everyone gets the same event, so allergens follow the sharing choice.
 *
 * Inferred: every field.
 */
export const ParticipantJoinedEventSchema = z.object({
  participant: GroupParticipantResponseSchema,
});

export type ParticipantJoinedEvent = z.infer<typeof ParticipantJoinedEventSchema>;

/**
 * ParticipantLeftEvent
 *
 * Inferred: every field.
 */
export const ParticipantLeftEventSchema = z.object({
  participant_id: z.uuid(),
  at: z.iso.datetime(),
});

export type ParticipantLeftEvent = z.infer<typeof ParticipantLeftEventSchema>;

/**
 * RestaurantDetail
 *
 * One restaurant in full.
 *
 * Inferred: every field except open_hours.
 */
export const RestaurantDetailSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  cuisine: z.string(),
  cuisines: z.array(z.string()),
  city: z.string(),
  lat: z.number(),
  lng: z.number(),
  rating: z.number().gte(0).lte(5),
  is_open: z.boolean(),
  eta_minutes: z.int().nullable(),
  open_hours: OpenHoursSchema.nullable(),
  description: z.string().nullable(),
});

export type RestaurantDetail = z.infer<typeof RestaurantDetailSchema>;

/**
 * RestaurantRef
 */
export const RestaurantRefSchema = z.object({
  id: z.uuid(),
  name: z.string(),
});

export type RestaurantRef = z.infer<typeof RestaurantRefSchema>;

/**
 * GroupResponse
 *
 * Full group state.
 *
 * Inferred: `restaurant` holds only the id and name.
 */
export const GroupResponseSchema = z.object({
  totals_by_participant_paise: z.record(z.string(), z.int().gte(0).lte(2147483647)),
  shared_total_paise: z.int().gte(0).lte(2147483647),
  grand_total_paise: z.int().gte(0).lte(2147483647),
  id: z.uuid(),
  status: GroupStatusSchema,
  restaurant: RestaurantRefSchema,
  expires_at: z.iso.datetime(),
  participants: z.array(GroupParticipantResponseSchema),
  items: z.array(GroupItemResponseSchema),
  my_participant_id: z.uuid(),
  max_participants: z.int(),
});

export type GroupResponse = z.infer<typeof GroupResponseSchema>;

/**
 * OrderDetail
 *
 * One order in full, for its owner only.
 */
export const OrderDetailSchema = z.object({
  id: z.uuid(),
  status: OrderStatusSchema,
  restaurant: RestaurantRefSchema,
  total_paise: z.int().gte(0).lte(2147483647),
  eta_minutes: z.int(),
  source: OrderSourceSchema,
  group_id: z.uuid().nullable(),
  placed_at: z.iso.datetime(),
  items: z.array(OrderItemResponseSchema),
  timeline: z.array(OrderEventResponseSchema),
  accepted_at: z.iso.datetime().nullable(),
  delivered_at: z.iso.datetime().nullable(),
  cancelled_at: z.iso.datetime().nullable(),
  cancel_reason: z.string().nullable(),
  delivery_address: z.string(),
});

export type OrderDetail = z.infer<typeof OrderDetailSchema>;

/**
 * OrderPreviewResponse
 *
 * A confirmation waiting to be placed.
 *
 * Inferred: the shape of `items`, which reuses the cart's.
 */
export const OrderPreviewResponseSchema = z.object({
  confirmation_id: z.uuid(),
  expires_at: z.iso.datetime(),
  total_paise: z.int().gte(0).lte(2147483647),
  restaurant: RestaurantRefSchema,
  items: z.array(CartItemResponseSchema),
  eta_minutes: z.int(),
  requires_budget_confirm: z.boolean(),
  budget_cap_paise: z.int().gte(0).lte(2147483647),
});

export type OrderPreviewResponse = z.infer<typeof OrderPreviewResponseSchema>;

/**
 * OrderProgress
 *
 * One order with its timeline, without the address. This is what assistants get to see.
 *
 * Inferred: every field except the existence of a timeline.
 */
export const OrderProgressSchema = z.object({
  id: z.uuid(),
  status: OrderStatusSchema,
  restaurant: RestaurantRefSchema,
  total_paise: z.int().gte(0).lte(2147483647),
  eta_minutes: z.int(),
  source: OrderSourceSchema,
  group_id: z.uuid().nullable(),
  placed_at: z.iso.datetime(),
  items: z.array(OrderItemResponseSchema),
  timeline: z.array(OrderEventResponseSchema),
  accepted_at: z.iso.datetime().nullable(),
  delivered_at: z.iso.datetime().nullable(),
  cancelled_at: z.iso.datetime().nullable(),
  cancel_reason: z.string().nullable(),
});

export type OrderProgress = z.infer<typeof OrderProgressSchema>;

/**
 * OrderSummary
 *
 * One row in the order history.
 *
 * Inferred: every field.
 */
export const OrderSummarySchema = z.object({
  id: z.uuid(),
  status: OrderStatusSchema,
  restaurant: RestaurantRefSchema,
  total_paise: z.int().gte(0).lte(2147483647),
  eta_minutes: z.int(),
  source: OrderSourceSchema,
  group_id: z.uuid().nullable(),
  placed_at: z.iso.datetime(),
});

export type OrderSummary = z.infer<typeof OrderSummarySchema>;

/**
 * OrderPage
 */
export const OrderPageSchema = z.object({
  items: z.array(OrderSummarySchema),
  next_cursor: z.string().nullable(),
  page_size: z.int(),
});

export type OrderPage = z.infer<typeof OrderPageSchema>;

/**
 * RestaurantSummary
 *
 * One search result. `description` is present only when asked for.
 *
 * Inferred: id, name, cuisine, cuisines, city, rating, is_open, and eta_minutes, which is
 * null when there is no delivery location to measure from.
 */
export const RestaurantSummarySchema = z.object({
  id: z.uuid(),
  name: z.string(),
  cuisine: z.string(),
  cuisines: z.array(z.string()),
  city: z.string(),
  rating: z.number().gte(0).lte(5),
  is_open: z.boolean(),
  eta_minutes: z.int().nullable(),
  description: z.string().nullish().default(null),
});

export type RestaurantSummary = z.infer<typeof RestaurantSummarySchema>;

/**
 * GroupInviteResponse
 *
 * What a share link shows before joining. Names and items stay hidden.
 */
export const GroupInviteResponseSchema = z.object({
  group_id: z.uuid(),
  restaurant_summary: RestaurantSummarySchema,
  participants_count: z.int(),
  expires_at: z.iso.datetime(),
});

export type GroupInviteResponse = z.infer<typeof GroupInviteResponseSchema>;

/**
 * RestaurantPage
 */
export const RestaurantPageSchema = z.object({
  items: z.array(RestaurantSummarySchema),
  next_cursor: z.string().nullable(),
  page_size: z.int(),
});

export type RestaurantPage = z.infer<typeof RestaurantPageSchema>;

/**
 * SignupRequest
 */
export const SignupRequestSchema = z.strictObject({
  email: z.email().max(320),
  password: z.string().min(12).max(128),
});

export type SignupRequest = z.infer<typeof SignupRequestSchema>;

/**
 * StatusChangedEvent
 */
export const StatusChangedEventSchema = z.object({
  status: OrderStatusSchema,
  at: z.iso.datetime(),
});

export type StatusChangedEvent = z.infer<typeof StatusChangedEventSchema>;

/**
 * StatusResponse
 *
 * What the web app needs to show a banner.
 *
 * Inferred: every field.
 */
export const StatusResponseSchema = z.object({
  status: z.enum(["ok", "degraded"]),
  message: z.string().nullable(),
});

export type StatusResponse = z.infer<typeof StatusResponseSchema>;

/**
 * SttProvider
 */
export const SttProviderSchema = z.enum(["web_speech", "groq_whisper"]);

export type SttProvider = z.infer<typeof SttProviderSchema>;

/**
 * TokenCreateRequest
 */
export const TokenCreateRequestSchema = z.strictObject({
  label: z.string().min(1).max(120),
});

export type TokenCreateRequest = z.infer<typeof TokenCreateRequestSchema>;

/**
 * TokenCreatedResponse
 *
 * The only response that carries the raw token.
 */
export const TokenCreatedResponseSchema = z.object({
  id: z.uuid(),
  label: z.string(),
  token: z.string(),
});

export type TokenCreatedResponse = z.infer<typeof TokenCreatedResponseSchema>;

/**
 * TokenSummary
 */
export const TokenSummarySchema = z.object({
  id: z.uuid(),
  label: z.string(),
  last_used_at: z.iso.datetime().nullable(),
  created_at: z.iso.datetime(),
});

export type TokenSummary = z.infer<typeof TokenSummarySchema>;

/**
 * TokenListResponse
 */
export const TokenListResponseSchema = z.object({
  items: z.array(TokenSummarySchema),
});

export type TokenListResponse = z.infer<typeof TokenListResponseSchema>;

/**
 * ToolErrorBody
 */
export const ToolErrorBodySchema = z.object({
  code: ErrorCodeSchema,
  message: z.string(),
  details: z.record(z.string(), JsonValueSchema),
});

export type ToolErrorBody = z.infer<typeof ToolErrorBodySchema>;

/**
 * ToolErrorResponse
 *
 * A blocked tool call, returned as a result so the agent can explain it.
 */
export const ToolErrorResponseSchema = z.object({
  ok: z.literal(false),
  error: ToolErrorBodySchema,
});

export type ToolErrorResponse = z.infer<typeof ToolErrorResponseSchema>;

/**
 * TtsProvider
 */
export const TtsProviderSchema = z.enum(["web_speech", "none"]);

export type TtsProvider = z.infer<typeof TtsProviderSchema>;

/**
 * UserSummary
 *
 * Returned by signup and login.
 *
 * Inferred: every field (id, email, created_at).
 */
export const UserSummarySchema = z.object({
  id: z.uuid(),
  email: z.string(),
  created_at: z.iso.datetime(),
});

export type UserSummary = z.infer<typeof UserSummarySchema>;

/**
 * VoiceChoice
 */
export const VoiceChoiceSchema = z.enum(["default", "female", "male"]);

export type VoiceChoice = z.infer<typeof VoiceChoiceSchema>;

/**
 * ProfilePatchRequest
 */
export const ProfilePatchRequestSchema = z.strictObject({
  diet: DietSchema.optional(),
  allergens: z.array(AllergenSchema).optional(),
  city: z.string().min(1).max(120).optional(),
  default_budget_paise: z.int().gte(0).lte(2147483647).optional(),
  voice_enabled: z.boolean().optional(),
  voice_choice: VoiceChoiceSchema.optional(),
  address: z.string().min(1).max(2000).optional(),
});

export type ProfilePatchRequest = z.infer<typeof ProfilePatchRequestSchema>;

/**
 * ProfileResponse
 */
export const ProfileResponseSchema = z.object({
  diet: DietSchema,
  allergens: z.array(AllergenSchema),
  city: z.string(),
  default_budget_paise: z.int().gte(0).lte(2147483647),
  voice_enabled: z.boolean(),
  voice_choice: VoiceChoiceSchema,
  has_address: z.boolean(),
});

export type ProfileResponse = z.infer<typeof ProfileResponseSchema>;

/**
 * MeResponse
 *
 * The signed-in user.
 *
 * Inferred: `profile` can be null, because signup does not create one.
 */
export const MeResponseSchema = z.object({
  id: z.uuid(),
  email: z.string(),
  profile: ProfileResponseSchema.nullable(),
  created_at: z.iso.datetime(),
});

export type MeResponse = z.infer<typeof MeResponseSchema>;

/**
 * VoiceConfirmRequest
 */
export const VoiceConfirmRequestSchema = z.strictObject({
  transcript: z.string().max(2000),
  pending_confirmation_id: z.uuid(),
});

export type VoiceConfirmRequest = z.infer<typeof VoiceConfirmRequestSchema>;

/**
 * VoiceConfirmResponse
 *
 * `reason` is set only when the phrase was not accepted.
 */
export const VoiceConfirmResponseSchema = z.object({
  accepted: z.boolean(),
  reason: z.literal("no_phrase_match").nullish().default(null),
});

export type VoiceConfirmResponse = z.infer<typeof VoiceConfirmResponseSchema>;

/**
 * VoiceEndReason
 */
export const VoiceEndReasonSchema = z.enum(["user_exit", "timeout", "error", "switched_to_text"]);

export type VoiceEndReason = z.infer<typeof VoiceEndReasonSchema>;

/**
 * VoicePhrasesResponse
 *
 * What a user may say to confirm an order, to be shown to them.
 */
export const VoicePhrasesResponseSchema = z.object({
  phrases: z.array(z.string()),
});

export type VoicePhrasesResponse = z.infer<typeof VoicePhrasesResponseSchema>;

/**
 * VoiceSessionCreateRequest
 */
export const VoiceSessionCreateRequestSchema = z.strictObject({
  stt_provider: SttProviderSchema,
  tts_provider: TtsProviderSchema.optional().default("web_speech"),
});

export type VoiceSessionCreateRequest = z.infer<typeof VoiceSessionCreateRequestSchema>;

/**
 * VoiceSessionEndRequest
 */
export const VoiceSessionEndRequestSchema = z.strictObject({
  ended_reason: VoiceEndReasonSchema,
});

export type VoiceSessionEndRequest = z.infer<typeof VoiceSessionEndRequestSchema>;

/**
 * VoiceSessionResponse
 */
export const VoiceSessionResponseSchema = z.object({
  id: z.uuid(),
  started_at: z.iso.datetime(),
});

export type VoiceSessionResponse = z.infer<typeof VoiceSessionResponseSchema>;

/**
 * VoiceTranscriptResponse
 *
 * What was said. Empty if the recording holds no clear speech.
 */
export const VoiceTranscriptResponseSchema = z.object({
  transcript: z.string(),
});

export type VoiceTranscriptResponse = z.infer<typeof VoiceTranscriptResponseSchema>;
