from urllib3.util.retry import Retry


def download_policy() -> Retry:
    return Retry(total=3, allowed_methods={"GET", "HEAD"}, status_forcelist={429, 503})


if __name__ == "__main__":
    policy = download_policy()
    assert policy.is_retry("GET", 503)
    assert not policy.is_retry("POST", 503)
    print("Download worker ready: retries safe methods only")
