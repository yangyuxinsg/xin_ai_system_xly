// 版权所有: kk
// TODO  MC8yOmFIVnBZMlhsdktEbXRLcmxqWm82UVRaTVRRPT06NDM1ZGVjODU=

import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"
// TODO  MS8yOmFIVnBZMlhsdktEbXRLcmxqWm82UVRaTVRRPT06NDM1ZGVjODU=

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
