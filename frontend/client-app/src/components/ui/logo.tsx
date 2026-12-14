import brandMark from "@/assets/brand-mark.svg";
import { cn } from "@/lib/utils";

interface LogoProps {
  size?: number;
  className?: string;
}

export function Logo({ size = 32, className }: LogoProps) {
  return (
    <img
      src={brandMark}
      alt="GE Aerospace"
      width={size}
      className={cn("h-auto shrink-0 select-none", className)}
      draggable={false}
    />
  );
}
