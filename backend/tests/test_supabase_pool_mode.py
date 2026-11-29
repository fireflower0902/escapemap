import json
import pytest
from app.supabase_storage import connection_url
from scripts.run_supabase_crawler import storage_error_details

URL='postgresql://postgres.example:pass%40%3Aword@aws-0-test.pooler.supabase.com:5432/postgres?application_name=crawler'


def test_transaction_mode_changes_only_shared_pooler_port():
 result=connection_url(URL,'transaction')
 assert result==URL.replace(':5432/',':6543/')
 assert connection_url(result,'transaction')==result
 assert connection_url(URL,'session')==URL


@pytest.mark.parametrize('url',[
 'postgresql://user:pass@db.example.supabase.co:5432/postgres',
 'postgresql://user:pass@evilpooler.supabase.com:5432/postgres',
 'postgresql://user:pass@aws-0-test.pooler.supabase.com:9999/postgres',
])
def test_no_unverified_host_or_port_rewrite(url):
 with pytest.raises(ValueError):connection_url(url,'transaction')


def test_pool_error_classification_does_not_leak_raw_message():
 error=RuntimeError('MaxClientsInSessionMode: pool_size limit secret-password')
 details=storage_error_details(error)
 assert details['category']=='pool_capacity'
 assert 'secret-password' not in json.dumps(details)
 assert storage_error_details(RuntimeError('unrecognized secret'))['category']=='unclassified_storage'
