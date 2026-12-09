import { clsx, type ClassValue } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'

// La escala tipográfica propia (index.css) tiene que estar registrada: si no, tailwind-merge toma
// `text-body` por un color y lo borra al juntarlo con `text-muted-foreground`, y el texto se queda
// con el tamaño heredado (más grande que el resto).
const twMerge = extendTailwindMerge({
  extend: {
    theme: { text: ['caption', 'body', 'lead', 'title', 'display', 'hero'] },
  },
})

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
