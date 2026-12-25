import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
  {
    rules: {
      // Número e data saem em português para todo mundo. Sem o idioma, o texto segue o do navegador
      // de quem abre: num Chrome em inglês, "1.302 palavras" vira "1,302 palavras".
      "no-restricted-syntax": [
        "error",
        {
          selector: "CallExpression[callee.property.name=/^toLocale(String|DateString|TimeString)$/][arguments.length=0]",
          message: 'Passe o idioma, como em toLocaleString("pt-BR"): sem ele, o texto segue o idioma do navegador de quem abre.',
        },
        {
          selector: "NewExpression[callee.object.name='Intl'][arguments.length=0]",
          message: 'Passe o idioma, como em new Intl.NumberFormat("pt-BR"): sem ele, o texto segue o idioma do navegador de quem abre.',
        },
      ],
    },
  },
]);

export default eslintConfig;
