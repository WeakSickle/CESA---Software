from flask import Flask, render_template_string

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Camera Feed & Settings</title>
  <style>
    body { margin: 0; background: #111; color: #fff; font-family: sans-serif; display: flex; flex-direction: column; height: 100vh; }
    header { display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; background: #1e1e1e; border-bottom: 1px solid #333; }
    a.btn { background: #d32f2f; color: #fff; padding: 8px 14px; text-decoration: none; border-radius: 4px; font-weight: bold; }
    iframe { flex: 1; width: 100%; border: none; background: #000; }
  </style>
</head>
<body>
  <header>
    <span><strong>Live Camera Feed</strong></span>
    <a class="btn" href="http://192.168.1.192" target="_blank">Open Camera Settings</a>
  </header>
  <iframe src="http://10.42.0.1:8889/cam" allow="autoplay; fullscreen"></iframe>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
