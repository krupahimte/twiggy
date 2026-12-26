import type { Allergen, Diet } from "@twiggy/schemas";

const diets: Record<Diet, { name: string; hint: string }> = {
  veg: { name: "Vegetarian", hint: "No meat, fish or eggs" },
  eggetarian: { name: "Eggetarian", hint: "Vegetarian, and eggs are fine" },
  jain: { name: "Jain", hint: "Only dishes marked Jain-friendly" },
  nonveg: { name: "Non-vegetarian", hint: "Everything, including meat and fish" },
};

const allergens: Record<Allergen, string> = {
  peanut: "Peanuts",
  tree_nut: "Tree nuts",
  dairy: "Dairy",
  gluten: "Gluten",
  egg: "Egg",
  soy: "Soy",
  fish: "Fish",
  crustaceans: "Prawns and crab",
  molluscs: "Molluscs",
  sesame: "Sesame",
  mustard: "Mustard",
  celery: "Celery",
  lupin: "Lupin",
  sulphites: "Sulphites",
};

/** All text the app shows, in one place so it can be translated. */
export const t = {
  brand: "Genie",
  title: "Genie: order food in one sentence",
  description:
    "Say what you feel like eating. Genie finds it and respects your diet and allergies.",
  skipToContent: "Skip to content",
  retry: "Try again",
  save: "Save",
  saved: "Saved",
  cancel: "Cancel",
  close: "Close",
  done: "Done",
  next: "Next",
  back: "Back",
  diets,
  allergens,

  errors: {
    unreachable: "We can't reach Genie right now. Check your connection, or try again in a minute.",
    unexpected: "Genie sent an answer we can't read. Refresh the page and try again.",
    crashed: "This page stopped working",
    crashedHint: "Nothing was ordered. Try again, or go back to the start.",
    notFound: "There's nothing here",
    notFoundHint: "The link may be old, or the address has a typo.",
    home: "Go to the start",
  },

  landing: {
    headline: "Order food in one sentence",
    pitch:
      "Tell Genie what you feel like eating. It searches the menus, keeps to your diet and allergies, and shows you the total before anything is ordered.",
    start: "Create an account",
    signIn: "Sign in",
  },

  example: {
    label: "Example of a conversation with Genie",
    ask: "Spicy paneer under ₹300, no nuts",
    answer: "Two that fit, both from Masala Kitchen 17 in Pune:",
    question: "Which one should I add?",
  },

  auth: {
    signUpTitle: "Create your account",
    logInTitle: "Welcome back",
    email: "Email",
    password: "Password",
    passwordHint: "At least 12 characters, with 3 of: lowercase, uppercase, digit, symbol.",
    signUp: "Create account",
    logIn: "Sign in",
    haveAccount: "Already have an account?",
    noAccount: "New here?",
    emailInvalid: "This doesn't look like an email address.",
    passwordMissing: "Enter your password.",
    passwordShort: "Use at least 12 characters.",
    passwordLong: "Use at most 128 characters.",
  },

  onboarding: {
    progress: (step: number, of: number) => `Step ${step} of ${of}`,
    dietTitle: "What do you eat?",
    dietHint: "Genie never adds a dish that doesn't fit.",
    allergensTitle: "Anything you're allergic to?",
    allergensHint: "Dishes that contain these are blocked, whoever asks for them.",
    deliveryTitle: "Where should food go?",
    deliveryHint: "Your address is stored encrypted, and we never show it to AI assistants.",
    finish: "Finish",
    dietMissing: "Choose one to go on.",
    allergensMissing: "Choose your allergies, or say that you have none.",
  },

  profile: {
    title: "Profile",
    diet: "Diet",
    allergens: "Allergies",
    noAllergens: "I have no allergies",
    city: "City",
    cityPlaceholder: "Choose a city",
    cityMissing: "Choose your city.",
    address: "Delivery address",
    addressHint: "House or flat, street, area and PIN code.",
    addressMissing: "Enter the address to deliver to.",
    addressSaved:
      "An address is saved. For your privacy it isn't shown. Enter a new one to replace it.",
    budget: "Usual budget per order",
    budgetHint: "In rupees. Genie uses it when it suggests food.",
    budgetInvalid: "Enter an amount in whole rupees, such as 500.",
    unfinished: "Finish your profile so Genie can order safely",
    unfinishedHint: "Genie needs to know what you eat and what you're allergic to.",
    finish: "Finish your profile",
  },

  memory: {
    title: "What Genie remembers",
    hint: "Genie remembers the orders you received, to suggest food you like. Nobody else sees them.",
    forget: "Forget my past orders",
    sureTitle: "Forget your past orders?",
    sureHint:
      "Genie stops using them for suggestions. You can't undo this. Your order history stays, and Genie remembers new orders again.",
    confirm: "Forget them",
    done: (count: number) =>
      count === 0
        ? "There was nothing to forget."
        : `Genie has forgotten ${count} ${count === 1 ? "order" : "orders"}.`,
  },

  nav: {
    label: "Main",
    chat: "Chat",
    settings: "Settings",
    settingsLabel: "Settings",
    open: "Open menu",
    title: "Menu",
    signOut: "Sign out",
    signOutFailed: "You're still signed in.",
  },

  session: {
    ended: "You've been signed out",
    endedHint: "Sign in again to continue. Your cart is still there.",
  },

  chat: {
    title: "Chat with Genie",
    new: "New chat",
    emptyTitle: "What do you feel like eating?",
    emptyHint: "Say it in your own words, or start with one of these:",
    examples: ["Paneer tikka under ₹250", "Two masala dosas, not spicy", "A light Jain dinner"],
    composer: "Message Genie",
    composerPlaceholder: "Spicy paneer under ₹300",
    composerEditing: "What should I change?",
    send: "Send",
    stop: "Stop",
    log: "Conversation",
    thinking: "Thinking…",
    failed: "Something went wrong. Try again in a moment.",
    goOn: "Go on",
    askPreview: "Preview my order",
    you: "You:",
    genie: "Genie:",
  },

  trace: {
    names: {
      search_restaurants: "Search restaurants",
      get_menu: "Read the menu",
      view_cart: "Check the cart",
      add_to_cart: "Add to cart",
      update_cart_item: "Change quantity",
      remove_from_cart: "Remove from cart",
      preview_order: "Preview the order",
      place_order: "Place the order",
      track_order: "Check the order",
      cancel_order: "Cancel the order",
      show_dishes: "Pick dishes to show",
    } as Record<string, string>,
    states: { running: "Running", done: "Done", refused: "Didn't work", stopped: "Stopped" },
    tool: "Tool",
    input: "Sent",
    output: "Result",
    noAnswer: "No answer",
    ms: (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`),
  },

  choices: {
    add: "Add",
    addLabel: (name: string) => `Add ${name}`,
    // By position, because a restaurant writes the name and could hide a request in it.
    pick: ["Add the first one", "Add the second one", "Add the third one"],
  },

  block: {
    title: "I can't add this",
    suggest: "Show me something similar that fits",
  },

  order: {
    review: "Review your order",
    from: "From",
    delivery: "Delivery",
    toSaved: "To your saved address",
    eta: (minutes: number) => `About ${minutes} min`,
    total: "Total",
    times: (n: number) => `${n} ×`,
    edit: "Edit",
    confirm: "Confirm",
    large: (total: string, cap: string) =>
      `${total} is more than ${cap}, so we ask twice before we order.`,
    confirmLarge: (total: string) => `Yes, order for ${total}`,
    placed: "Order placed",
    expired: "This preview has expired. Nothing was ordered.",
    replaced: "There's a newer preview below.",
    changed: "Your cart has changed since this preview.",
    again: "Preview again",
    failedTitle: "Your order was NOT placed",
    unknownTitle: "We don't know if your order went through",
    unknownHint:
      "We lost the connection before the answer came. Trying again is safe: you can't be charged for the same order twice.",
    status: {
      PLACED: "Order placed",
      ACCEPTED: "Accepted by the restaurant",
      PREPARING: "Being prepared",
      OUT_FOR_DELIVERY: "On its way",
      DELIVERED: "Delivered",
      CANCELLED: "Cancelled",
    },
    label: "Your order",
    arrives: (time: string) => `Arrives around ${time}`,
  },

  cart: {
    title: "Cart",
    count: (n: number) => (n === 1 ? "1 item" : `${n} items`),
    empty: "Your cart is empty. Tell Genie what you'd like.",
    loading: "Loading your cart",
    clear: "Clear",
    clearTitle: "Clear your cart?",
    clearHint: "This removes every dish in it.",
    clearConfirm: "Clear cart",
    subtotal: "Subtotal",
    preview: "Preview order",
    open: "View cart",
    remove: (name: string) => `Remove ${name}`,
    more: (name: string) => `One more ${name}`,
    fewer: (name: string) => `One less ${name}`,
    quantity: (name: string, n: number) => `${name}: ${n}`,
  },

  dish: {
    spice: (level: number) => `Spice ${level} of 5`,
    prep: (minutes: number) => `${minutes} min`,
  },

  restaurant: {
    rating: (value: number) => `Rated ${value} of 5`,
    eta: (minutes: number) => `${minutes} min`,
    menu: "View menu",
    closed: "Closed",
  },

  tokens: {
    title: "Access tokens",
    hint: "A token lets an AI assistant, such as Claude Desktop, search, fill your cart and order for you. Treat it like a password.",
    empty: "Generate a bearer token to use Genie from Claude Desktop.",
    loading: "Loading your tokens",
    generate: "Generate new",
    generateTitle: "Generate a token",
    label: "Name",
    labelHint: "Where you'll use it, such as claude-desktop.",
    labelMissing: "Give the token a name.",
    create: "Generate",
    readyTitle: "Copy your token now",
    readyHint: "You won't be able to see it again after you close this.",
    value: "Your token",
    copy: "Copy",
    copied: "Copied",
    copyFailed: "Copying didn't work. Select the token and copy it yourself.",
    created: (date: string) => `Created ${date}`,
    used: (date: string) => `Last used ${date}`,
    unused: "Never used",
    revoke: "Revoke",
    revokeLabel: (label: string) => `Revoke ${label}`,
    revokeTitle: (label: string) => `Revoke ${label}?`,
    revokeHint: "Whatever uses this token stops working at once. This can't be undone.",
  },
};
