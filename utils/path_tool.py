import os


def get_project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_abs_path(relativee_path: str) -> str:
    return os.path.join(get_project_root(), relativee_path)


if __name__ == "__main__":
    print(get_abs_path("config/config.txt"))
