import type { ButtonHTMLAttributes } from "react";

import { cn } from "../../lib/utils";

export const buttonClasses = "iv-button";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement>;

export function Button({ className, ...props }: ButtonProps) {
  return (
    <button
      className={cn(buttonClasses, className)}
      {...props}
    />
  );
}
