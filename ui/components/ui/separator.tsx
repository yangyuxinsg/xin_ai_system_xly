"use client";
// 版权所有: kk


import * as React from "react";
import * as SeparatorPrimitive from "@radix-ui/react-separator";
import { cn } from "@/lib/utils";
// NOTE  MC8yOmFIVnBZMlhsdktEbXRLcmxqWm82U2tSd01nPT06ZDgyZDkyMmI=

const Separator = React.forwardRef<
  React.ElementRef<typeof SeparatorPrimitive.Root>,
  React.ComponentPropsWithoutRef<typeof SeparatorPrimitive.Root>
>(
  (
    { className, orientation = "horizontal", decorative = true, ...props },
    ref
  ) => (
    <SeparatorPrimitive.Root
      ref={ref}
      decorative={decorative}
      orientation={orientation}
      className={cn(
        "shrink-0 bg-border",
        orientation === "horizontal" ? "h-[1px] w-full" : "h-full w-[1px]",
        className
      )}
      {...props}
    />
  )
);
Separator.displayName = SeparatorPrimitive.Root.displayName;
// FIXME  MS8yOmFIVnBZMlhsdktEbXRLcmxqWm82U2tSd01nPT06ZDgyZDkyMmI=

export { Separator };

