import type { Item } from "@/lib/schema";

const ANSWERS = [
  { name: "Useful", useful: true },
  { name: "Not useful", useful: false },
];

type Props = { item: Item; busy: boolean; onAnswer: (useful: boolean | null) => void };

/** Pressing the chosen answer again takes it back. */
export function ItemFeedback({ item, busy, onAnswer }: Props) {
  return (
    <div className="mt-1 flex flex-wrap gap-x-4">
      {ANSWERS.map(({ name, useful }) => {
        const chosen = item.useful === useful;
        return (
          <button
            key={name}
            type="button"
            className={`min-h-8 cursor-pointer text-base ${chosen ? "text-ink font-bold" : "text-slate underline underline-offset-4"}`}
            aria-label={`${name}: ${item.text}`}
            aria-pressed={chosen}
            aria-disabled={busy}
            onClick={() => onAnswer(chosen ? null : useful)}
          >
            {chosen && <span aria-hidden="true">✓ </span>}
            {name}
          </button>
        );
      })}
    </div>
  );
}
