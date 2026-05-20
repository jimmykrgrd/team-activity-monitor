```diff
- from flask import Flask
- def create_app() -> Flask: ...
+ from types import SimpleNamespace
+ def create_question_service(): ...
+     return SimpleNamespace(run_question=..., jira=..., bitbucket=..., settings=...)
```
