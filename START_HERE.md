# Start Here — DIIAI-20 Ollama API

Follow these steps in order. These instructions are for Windows.

## A. Install the local AI model (one-time setup)

1. Download and install Ollama: <https://ollama.com/download/windows>.
2. Open a **new PowerShell** window.
3. Run:

   ```powershell
   ollama pull llama3.2:1b
   ```

4. Wait for the download to finish. Verify it with:

   ```powershell
   ollama list
   ```

You should see `llama3.2:1b` in the model list. Keep Ollama running.

## B. Install and start this Python API

1. Extract the ZIP file.
2. Open the extracted `ollama-api-project` folder.
3. Click the folder address bar, type `powershell`, and press Enter. PowerShell opens in the correct folder.
4. Run:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\scripts\setup_windows.ps1
   .\run_windows.bat
   ```

5. Keep the black terminal window open. That means the API server is running.

## C. Check that it works

1. Open this URL in your browser: <http://127.0.0.1:8000/health>.
2. Check that `ollama.status` says `connected` and `model_available` says `true`.
3. Open <http://127.0.0.1:8000/docs>.
4. Expand **POST /generate**, click **Try it out**, and use this JSON:

   ```json
   {
     "prompt": "Explain artificial intelligence in simple words."
   }
   ```

5. Click **Execute**. You should receive a JSON response containing the model's generated text.

## D. Run Postman and capture your assignment evidence

Import both files from the `postman` folder into Postman. Select the local environment and run the three requests in order. Take screenshots of the successful GET and POST responses, then attach them to the assignment comment. The third request intentionally checks that a blank prompt is rejected with HTTP 422.

## If something fails

- `ollama` is not recognized: reinstall Ollama and reopen PowerShell.
- `model_available` is false: run `ollama pull llama3.2:1b`.
- Ollama says it cannot bind/listen on its port: it may already be running in the Ollama app; do not start a second copy.
- Python import error: run `.\scripts\setup_windows.ps1` again.
- API port 8000 is in use: stop the other app using it, or change the port in `run_windows.bat` and the Postman `base_url` variable.

For full details, error codes, and automated tests, read `README.md`.
