# Contribuir a REZE

¡Gracias por tu interés en mejorar **REZE**!

## Reglas básicas
1. **Privacidad primero:** nunca hagas commit de `.env`, `*.db`, `contexto.md`, `personalidad.md`, `bloques.yaml`, `credentials.json`, `token.json` ni `backups/`.
2. **Lógica determinista:** cualquier cálculo numérico, suma financiera, prioridad de tareas o hueco de calendario debe vivir en Python/SQL, nunca en el prompt de la IA.
3. **Pruebas:** antes de abrir un Pull Request, asegúrate de que toda la suite pase:
   ```bash
   pytest -v
   ```
