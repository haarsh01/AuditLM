import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { truncateId } from "@/lib/format";

export function MonoId({ id, headLength = 14 }: { id: string; headLength?: number }) {
  const short = truncateId(id, headLength);
  if (short === id) {
    return <span className="font-data text-foreground-muted">{id}</span>;
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="font-data cursor-default text-foreground-muted">{short}</span>
      </TooltipTrigger>
      <TooltipContent className="font-data">{id}</TooltipContent>
    </Tooltip>
  );
}
