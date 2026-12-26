import { DishRow, Price } from "@/components/cart/DishRow";
import { rupees } from "@/lib/format";
import { t } from "@/lib/strings";
import { ChatBubble } from "./ChatBubble";

// Both dishes are in the dataset with exactly these values.
const DISHES = [
  { name: "Kadai Paneer (Special)", spice: 3, prepMinutes: 10, paise: 22_800 },
  { name: "Kadai Paneer", spice: 3, prepMinutes: 25, paise: 28_600 },
];

/** Shows visitors what ordering looks like, built from the app's own parts. */
export function ExampleChat() {
  return (
    <figure
      aria-label={t.example.label}
      className="grid gap-3 rounded-lg border border-subtle bg-bg p-4 sm:p-6"
    >
      <ChatBubble from="user">{t.example.ask}</ChatBubble>
      <ChatBubble from="agent">
        <p>{t.example.answer}</p>
        <ul className="my-2 divide-y divide-(--border-color-subtle)">
          {DISHES.map(({ paise, ...dish }) => (
            <li key={dish.name} className="py-2.5">
              <DishRow {...dish} diet="veg">
                <Price>{rupees(paise)}</Price>
              </DishRow>
            </li>
          ))}
        </ul>
        <p>{t.example.question}</p>
      </ChatBubble>
    </figure>
  );
}
