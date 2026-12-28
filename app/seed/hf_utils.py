from pathlib import Path


def load_custom_model_from_hf(repo_id, model_filename, config_filename=None):
    folder = Path("../../models") / repo_id.split("/")[-1]
    model = str(folder / model_filename)
    return (model, str(folder / config_filename)) if config_filename else model
