"use client";
// 版权所有: kk

// NOTE  MC8yOmFIVnBZMlhsdktEbXRLcmxqWm82Wm1wSVRRPT06YWZhNmUyNDY=

import * as React from "react";
import * as LabelPrimitive from "@radix-ui/react-label";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const labelVariants = cva(
  "text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70"
);

const Label = React.forwardRef<
  React.ElementRef<typeof LabelPrimitive.Root>,
  React.ComponentPropsWithoutRef<typeof LabelPrimitive.Root> &
    VariantProps<typeof labelVariants>
>(({ className, ...props }, ref) => (
  <LabelPrimitive.Root
    ref={ref}
    className={cn(labelVariants(), className)}
    {...props}
  />
));
Label.displayName = LabelPrimitive.Root.displayName;
// FIXME  MS8yOmFIVnBZMlhsdktEbXRLcmxqWm82Wm1wSVRRPT06YWZhNmUyNDY=

export { Label };

