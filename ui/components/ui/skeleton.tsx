// 版权所有: kk

import { cn } from "@/lib/utils";
// eslint-disable  MC8yOmFIVnBZMlhsdktEbXRLcmxqWm82YTFaMGJnPT06NWZlMzU4N2M=

function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("animate-pulse rounded-md bg-muted", className)}
      {...props}
    />
  );
}
// FIXME  MS8yOmFIVnBZMlhsdktEbXRLcmxqWm82YTFaMGJnPT06NWZlMzU4N2M=

export { Skeleton };
