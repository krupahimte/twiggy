import { createMCPClient } from "@ai-sdk/mcp";
import { API } from "./backend.ts";

/** Opens the shop's tools for the user who owns this token. */
export const openShop = (token: string) =>
  createMCPClient({
    clientName: "genie-web",
    transport: {
      type: "http",
      url: `${API}/mcp`,
      headers: { Authorization: `Bearer ${token}`, "X-Client-Name": "genie-web" },
      // The token must not follow a redirect to anywhere else.
      redirect: "error",
    },
  });
