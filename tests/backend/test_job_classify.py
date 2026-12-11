from dbxauto.jobs import JobService


def classify(state, err):
    return JobService.classify(state, err)


def test_notebook_exception_is_a_repairable_code_failure():
    # The exact shape Databricks returned in live run r20261211777q.
    err = ("INTERNAL_ERROR INTERNAL_ERROR: Task notebook failed with message: Workload failed, see run output for details. "
           "[NOT_SUPPORTED_WITH_SERVERLESS] PERSIST TABLE is not supported on serverless compute.\nAnalysisException Traceback")
    assert classify("FAILED", err) == "code_exception"


def test_platform_failures_stay_infrastructure():
    assert classify("INTERNAL_ERROR", "INTERNAL_ERROR: the run could not start") == "infrastructure"
    assert classify("FAILED", "PERMISSION_DENIED: no access to the table") == "infrastructure"
    assert classify("FAILED", "Task notebook failed: PERMISSION_DENIED on schema") == "infrastructure"
    assert classify("TIMEDOUT", None) == "timeout"
    assert classify("SUCCESS", None) is None
