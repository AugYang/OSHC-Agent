CREATE TABLE claims (
    member_id TEXT NOT NULL,
    claim_number TEXT NOT NULL,
    status TEXT NOT NULL,
    next_step TEXT NOT NULL,
    PRIMARY KEY (member_id, claim_number)
);

INSERT INTO claims VALUES
    ('DEMO-001', 'CLM-1001', '待补充材料', '请在原理赔记录上传付款凭证'),
    ('DEMO-001', 'CLM-1002', '处理中', '暂无需操作，请在模拟会员门户查看更新'),
    ('DEMO-002', 'CLM-2001', '处理中', '请在模拟会员门户查看更新');
