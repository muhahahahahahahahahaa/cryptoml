import { ranges } from "@/config/market";

type Props = {
  selected: number;
  onSelect: (index: number) => void;
};

export function RangeSelector({ selected, onSelect }: Props) {
  return (
    <div className="intervals" role="group" aria-label="Лааны хугацаа">
      {ranges.map(([label, duration], index) => (
        <button key={label} title={duration} aria-label={duration} aria-pressed={selected === index} onClick={() => onSelect(index)}>
          {label}
        </button>
      ))}
    </div>
  );
}
