import { useEffect, useState } from "react";
import { dominantColor, headerTone } from "../lib/color";

/** Header color: sampled from artwork when possible, else the fallback (e.g. subject color). */
export function useDominantColor(url: string | null | undefined, fallback: string | null | undefined): string {
  const base = headerTone(fallback || "#535353");
  const [color, setColor] = useState<string>(base);
  useEffect(() => {
    let alive = true;
    setColor(base);
    if (url) dominantColor(url).then((c) => alive && c && setColor(c));
    return () => {
      alive = false;
    };
  }, [url, base]);
  return color;
}
